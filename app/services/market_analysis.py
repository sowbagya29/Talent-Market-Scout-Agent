"""Unified market intelligence analysis service orchestrating salary, skill, and demand."""

from __future__ import annotations

from app.models.job_posting import JobPosting
from app.models.market_analysis import ConfidenceIndicator, MarketAnalysisResult
from app.services.demand_analysis import analyze_demand
from app.services.salary_analysis import analyze_salaries
from app.services.skill_extraction import extract_skills


def _compute_data_coverage_pct(postings: list[JobPosting]) -> float:
    """Compute percentage of core analytical attributes populated across postings."""
    if not postings:
        return 0.0
    total_slots = len(postings) * 4  # company, location, description, salary
    filled_slots = 0
    for posting in postings:
        if posting.company:
            filled_slots += 1
        if posting.location:
            filled_slots += 1
        if posting.description:
            filled_slots += 1
        if posting.salary_min is not None or posting.salary_max is not None:
            filled_slots += 1
    return round((filled_slots / total_slots) * 100.0, 1)


def _overall_confidence(sample_size: int) -> ConfidenceIndicator:
    if sample_size < 3:
        return "insufficient"
    if sample_size < 10:
        return "low"
    if sample_size < 25:
        return "moderate"
    return "high"


def analyze_market(postings: list[JobPosting]) -> MarketAnalysisResult:
    """Run deterministic salary, skill, and demand analyses with reliability metadata."""
    sample_size = len(postings)
    salary_result = analyze_salaries(postings)
    skill_result = extract_skills(postings)
    demand_result = analyze_demand(postings)

    coverage_pct = _compute_data_coverage_pct(postings)
    confidence = _overall_confidence(sample_size)

    missing_data: list[str] = []
    if sample_size == 0:
        missing_data.append("No retrieved job postings available for analysis.")
    else:
        if salary_result.postings_without_salary > 0:
            missing_data.append(
                f"Salary omitted on {salary_result.postings_without_salary} of {sample_size} "
                "posting(s)."
            )
        if skill_result.postings_without_descriptions > 0:
            missing_data.append(
                f"Job description omitted on {skill_result.postings_without_descriptions} of "
                f"{sample_size} posting(s)."
            )
        if demand_result.undisclosed_employer_count > 0:
            missing_data.append(
                f"Employer name omitted on {demand_result.undisclosed_employer_count} of "
                f"{sample_size} posting(s)."
            )
        if demand_result.undisclosed_location_count > 0:
            missing_data.append(
                f"Location omitted on {demand_result.undisclosed_location_count} of "
                f"{sample_size} posting(s)."
            )

    combined_warnings: list[str] = []
    seen_warnings: set[str] = set()
    for source_list in (
        salary_result.warnings,
        skill_result.warnings,
        demand_result.warnings,
    ):
        for warning in source_list:
            if warning not in seen_warnings:
                seen_warnings.add(warning)
                combined_warnings.append(warning)

    if 0 < sample_size < 15:
        sample_disclaimer = (
            f"Retrieved sample contains {sample_size} deduplicated posting(s) from Adzuna; "
            "this represents a bounded sample rather than the complete labour market."
        )
        if sample_disclaimer not in seen_warnings:
            combined_warnings.insert(0, sample_disclaimer)

    reliability_summary = (
        f"Analyzed {sample_size} deduplicated posting(s) with {coverage_pct}% core-field coverage "
        f"(confidence: {confidence})."
        if sample_size > 0
        else "Insufficient evidence: 0 job postings available for market analysis."
    )

    return MarketAnalysisResult(
        sample_size=sample_size,
        data_coverage_pct=coverage_pct,
        salary_analysis=salary_result,
        skill_analysis=skill_result,
        demand_analysis=demand_result,
        overall_confidence=confidence,
        reliability_summary=reliability_summary,
        missing_data_summary=missing_data,
        warnings=combined_warnings,
        methodology_notes=[
            salary_result.methodology,
            skill_result.methodology,
            demand_result.methodology,
        ],
    )
