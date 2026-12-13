"""Unit tests for deterministic JobPosting deduplication."""

from __future__ import annotations

from app.models.job_posting import JobPosting
from app.services.deduplication import deduplicate_postings


def test_deduplicate_by_adzuna_id_preserves_most_complete_record() -> None:
    """Duplicate Adzuna IDs should collapse and retain the richest record."""
    sparse = JobPosting(
        job_id="55501",
        title="Python Developer",
        location="Bengaluru",
    )
    rich = JobPosting(
        job_id="55501",
        title="Python Developer",
        company="Acme Systems",
        location="Bengaluru",
        description="Full backend engineering role building scalable APIs.",
        redirect_url="https://www.adzuna.in/land/ad/55501",
        salary_min=1500000,
        salary_max=2200000,
        salary_currency="INR",
    )

    deduped, removed = deduplicate_postings([sparse, rich])

    assert removed == 1
    assert len(deduped) == 1
    assert deduped[0].job_id == "55501"
    assert deduped[0].company == "Acme Systems"
    assert deduped[0].salary_min == 1500000
    assert deduped[0].description == "Full backend engineering role building scalable APIs."


def test_deduplicate_missing_ids_with_normalized_fallback_fields() -> None:
    """Records without job_id should deduplicate using normalized title/company/location/url."""
    first = JobPosting(
        job_id=None,
        title="Senior Java   Developer",
        company="Beta Tech",
        location="Hyderabad, Telangana",
        redirect_url="https://example.com/jobs/java-1/",
    )
    second = JobPosting(
        job_id=None,
        title="senior java developer",
        company="  beta tech ",
        location="hyderabad, telangana",
        redirect_url="https://example.com/jobs/java-1",
        description="Lead microservices development.",
        contract_type="permanent",
    )

    deduped, removed = deduplicate_postings([first, second])

    assert removed == 1
    assert len(deduped) == 1
    assert deduped[0].description == "Lead microservices development."
    assert deduped[0].contract_type == "permanent"


def test_deduplicate_keeps_distinct_vacancies_with_similar_titles() -> None:
    """Genuinely different vacancies with similar titles must not be collapsed."""
    job_a = JobPosting(
        job_id="1001",
        title="Python Developer",
        company="Company A",
        location="Bengaluru",
    )
    job_b = JobPosting(
        job_id="1002",
        title="Python Developer",
        company="Company A",
        location="Bengaluru",
    )
    job_c = JobPosting(
        job_id=None,
        title="Python Developer",
        company="Company B",
        location="Bengaluru",
        redirect_url="https://example.com/b/1",
    )
    job_d = JobPosting(
        job_id=None,
        title="Python Developer",
        company="Company B",
        location="Bengaluru",
        redirect_url="https://example.com/b/2",
    )

    deduped, removed = deduplicate_postings([job_a, job_b, job_c, job_d])

    assert removed == 0
    assert len(deduped) == 4
