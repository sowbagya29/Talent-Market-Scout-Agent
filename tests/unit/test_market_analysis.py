"""Unit tests for salary analysis, skill extraction, demand analysis, and reliability."""

from __future__ import annotations

from app.models.job_posting import JobPosting
from app.services.market_analysis import analyze_market
from app.services.salary_analysis import analyze_salaries
from app.services.skill_extraction import extract_skills


def test_salary_analysis_separates_currencies_and_confirmed_vs_predicted() -> None:
    """Different currencies and predicted vs confirmed salaries must never be mixed."""
    postings = [
        JobPosting(
            job_id="1",
            title="Python Developer",
            salary_min=1000000,
            salary_max=1400000,
            salary_currency="INR",
            salary_is_predicted=False,
        ),
        JobPosting(
            job_id="2",
            title="Python Developer",
            salary_min=1600000,
            salary_max=2000000,
            salary_currency="INR",
            salary_is_predicted=False,
        ),
        JobPosting(
            job_id="3",
            title="Python Developer",
            salary_min=900000,
            salary_max=1100000,
            salary_currency="INR",
            salary_is_predicted=True,
        ),
        JobPosting(
            job_id="4",
            title="Python Developer",
            salary_min=120000,
            salary_max=None,  # incomplete single-bound range
            salary_currency="USD",
            salary_is_predicted=False,
        ),
        JobPosting(
            job_id="5",
            title="Python Developer",
        ),
    ]

    result = analyze_salaries(postings)

    assert result.total_postings == 5
    assert result.postings_with_salary == 4
    assert result.postings_without_salary == 1
    assert result.salary_disclosure_rate_pct == 80.0
    assert result.confirmed_salary_postings == 3
    assert result.predicted_salary_postings == 1
    assert result.incomplete_range_postings == 1
    assert result.currencies_detected == ["INR", "USD"]

    inr = next(c for c in result.by_currency if c.currency == "INR")
    assert inr.confirmed_stats is not None
    assert inr.confirmed_stats.sample_size == 2
    assert inr.confirmed_stats.min_salary == 1000000.0
    assert inr.confirmed_stats.max_salary == 2000000.0
    assert inr.confirmed_stats.average_salary == 1500000.0
    assert inr.confirmed_stats.median_salary == 1500000.0
    assert inr.predicted_stats is not None
    assert inr.predicted_stats.sample_size == 1
    assert inr.predicted_stats.average_salary == 1000000.0

    usd = next(c for c in result.by_currency if c.currency == "USD")
    assert usd.confirmed_stats is not None
    assert usd.confirmed_stats.incomplete_range_count == 1
    assert usd.confirmed_stats.average_salary == 120000.0


def test_salary_analysis_handles_missing_and_predicted_only_salaries() -> None:
    """Missing salaries and predicted-only samples must produce clear warnings."""
    empty_salary = analyze_salaries([JobPosting(job_id="1", title="Backend Engineer")])
    assert empty_salary.postings_with_salary == 0
    assert empty_salary.salary_disclosure_rate_pct == 0.0
    assert empty_salary.confidence_indicator == "insufficient"

    predicted_only = analyze_salaries(
        [
            JobPosting(
                job_id="2",
                title="Backend Engineer",
                salary_min=1000000,
                salary_max=1200000,
                salary_currency="INR",
                salary_is_predicted=True,
            )
        ]
    )
    assert predicted_only.confirmed_salary_postings == 0
    assert predicted_only.predicted_salary_postings == 1
    assert any("algorithmically predicted" in w for w in predicted_only.warnings)
    assert predicted_only.by_currency[0].confirmed_stats is None


def test_skill_extraction_normalizes_aliases_and_deduplicates_per_posting() -> None:
    """Repeated skill mentions inside a single posting must count only once."""
    postings = [
        JobPosting(
            job_id="1",
            title="Python Backend Developer (Python / FastAPI)",
            description=(
                "Write Python, python3, and FastAPI services on PostgreSQL, Postgres, "
                "and Kubernetes (k8s) deployed to Amazon Web Services (AWS)."
            ),
        ),
        JobPosting(
            job_id="2",
            title="Python Data Engineer",
            description="Python, SQL, Docker, and AWS experience; manage requirements.txt.",
        ),
    ]

    skills = extract_skills(postings)

    assert skills.total_postings == 2
    assert skills.postings_with_extracted_skills == 2
    by_name = {item.skill: item for item in skills.top_skills}
    assert "TypeScript" not in by_name
    assert by_name["Python"].posting_count == 2
    assert by_name["Python"].demand_pct == 100.0
    assert by_name["PostgreSQL"].posting_count == 1
    assert by_name["PostgreSQL"].demand_pct == 50.0
    assert by_name["AWS"].posting_count == 2
    assert by_name["Kubernetes"].posting_count == 1


def test_market_analysis_empty_and_small_sample_reliability() -> None:
    """Empty and small datasets must report explicit sample-size reliability warnings."""
    empty_analysis = analyze_market([])
    assert empty_analysis.sample_size == 0
    assert empty_analysis.overall_confidence == "insufficient"
    assert empty_analysis.data_coverage_pct == 0.0
    assert empty_analysis.demand_analysis.total_postings == 0

    small_postings = [
        JobPosting(
            job_id="1",
            title="Senior Python Engineer",
            company="Alpha Labs",
            location="Bengaluru",
            description="Hybrid role using Python and Docker.",
        ),
        JobPosting(
            job_id="2",
            title="Python Developer",
            company=None,
            location="Hyderabad",
            description="Remote Python role.",
        ),
    ]
    small_analysis = analyze_market(small_postings)
    assert small_analysis.sample_size == 2
    assert small_analysis.overall_confidence == "insufficient"
    assert small_analysis.demand_analysis.undisclosed_employer_count == 1
    assert any("bounded sample" in w for w in small_analysis.warnings)
    locs = {item.label: item.count for item in small_analysis.demand_analysis.location_demand}
    assert locs == {"Bengaluru": 1, "Hyderabad": 1}
