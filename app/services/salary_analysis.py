"""Salary analysis service separating currencies and confirmed vs predicted compensation."""

from __future__ import annotations

from collections import defaultdict
from statistics import mean, median

from app.models.job_posting import JobPosting
from app.models.market_analysis import (
    ConfidenceIndicator,
    CurrencySalaryStats,
    SalaryAnalysisResult,
    SalaryBucket,
    SalaryMetricSummary,
)

_METHODOLOGY = (
    "Salaries are grouped strictly by currency and prediction status (confirmed vs predicted vs "
    "unspecified). Midpoints ((salary_min + salary_max) / 2) are used for average and median "
    "calculations; incomplete single-bound records use the available bound and are counted "
    "separately. Predicted salaries are never merged into confirmed benchmarks."
)


def _confidence_for_sample(count: int) -> ConfidenceIndicator:
    if count < 3:
        return "insufficient"
    if count < 10:
        return "low"
    if count < 25:
        return "moderate"
    return "high"


def _currency_bucket_key(posting: JobPosting) -> str:
    """Resolve non-combinable currency key without fabricating missing currency tags."""
    if posting.salary_currency:
        return posting.salary_currency.strip().upper()
    if posting.country:
        return f"UNSPECIFIED ({posting.country.strip().upper()})"
    return "UNSPECIFIED"


def _build_distribution_buckets(values: list[float]) -> list[SalaryBucket]:
    """Build 4 equal-width salary buckets only when sample size >= 5 and spread > 0."""
    if len(values) < 5:
        return []
    low = min(values)
    high = max(values)
    if high <= low:
        return []

    num_buckets = 4
    width = (high - low) / num_buckets
    buckets: list[SalaryBucket] = []

    for idx in range(num_buckets):
        start = low + idx * width
        end = high if idx == num_buckets - 1 else low + (idx + 1) * width
        if idx == num_buckets - 1:
            count = sum(1 for v in values if start <= v <= end)
        else:
            count = sum(1 for v in values if start <= v < end)
        buckets.append(
            SalaryBucket(
                range_label=f"{round(start):,} - {round(end):,}",
                min_bound=round(start, 2),
                max_bound=round(end, 2),
                posting_count=count,
            )
        )
    return buckets


def _summarize_salary_group(records: list[JobPosting]) -> SalaryMetricSummary | None:
    """Compute descriptive statistics for a homogeneous group of salary-bearing postings."""
    if not records:
        return None

    lows: list[float] = []
    highs: list[float] = []
    midpoints: list[float] = []
    incomplete_count = 0

    for posting in records:
        s_min = posting.salary_min
        s_max = posting.salary_max
        if s_min is not None and s_max is not None:
            lows.append(s_min)
            highs.append(s_max)
            midpoints.append((s_min + s_max) / 2.0)
        elif s_min is not None:
            lows.append(s_min)
            highs.append(s_min)
            midpoints.append(s_min)
            incomplete_count += 1
        elif s_max is not None:
            lows.append(s_max)
            highs.append(s_max)
            midpoints.append(s_max)
            incomplete_count += 1

    if not midpoints:
        return None

    return SalaryMetricSummary(
        sample_size=len(midpoints),
        min_salary=round(min(lows), 2),
        max_salary=round(max(highs), 2),
        average_salary=round(mean(midpoints), 2),
        median_salary=round(median(midpoints), 2),
        incomplete_range_count=incomplete_count,
        distribution_buckets=_build_distribution_buckets(midpoints),
    )


def analyze_salaries(postings: list[JobPosting]) -> SalaryAnalysisResult:
    """Analyze salary levels and disclosure rates across normalized JobPosting records."""
    total = len(postings)
    if total == 0:
        return SalaryAnalysisResult(
            total_postings=0,
            methodology=_METHODOLOGY,
            warnings=["No job postings provided; salary analysis cannot be computed."],
            confidence_indicator="insufficient",
        )

    salary_postings = [p for p in postings if p.salary_min is not None or p.salary_max is not None]
    with_salary = len(salary_postings)
    without_salary = total - with_salary
    disclosure_pct = round((with_salary / total) * 100.0, 1)

    confirmed_total = sum(1 for p in salary_postings if p.salary_is_predicted is False)
    predicted_total = sum(1 for p in salary_postings if p.salary_is_predicted is True)
    unspecified_flag_total = sum(1 for p in salary_postings if p.salary_is_predicted is None)
    incomplete_total = sum(
        1 for p in salary_postings if (p.salary_min is None) != (p.salary_max is None)
    )

    grouped_by_currency: dict[str, list[JobPosting]] = defaultdict(list)
    for posting in salary_postings:
        grouped_by_currency[_currency_bucket_key(posting)].append(posting)

    currency_stats: list[CurrencySalaryStats] = []
    warnings: list[str] = []

    if with_salary == 0:
        warnings.append(
            "None of the retrieved postings disclosed salary figures (0% disclosure rate)."
        )
    elif confirmed_total == 0 and predicted_total > 0:
        warnings.append(
            "All salary-bearing postings in this sample are algorithmically predicted; "
            "no employer-confirmed salary benchmarks are available."
        )

    if len(grouped_by_currency) > 1:
        warnings.append(
            "Multiple currency groups detected; benchmarks are reported separately per currency "
            "and never combined."
        )

    if any(key.startswith("UNSPECIFIED") for key in grouped_by_currency):
        warnings.append(
            "Some postings include numeric salaries without an explicit API salary_currency tag; "
            "currency was not fabricated and is grouped under UNSPECIFIED."
        )

    if incomplete_total > 0:
        warnings.append(
            f"{incomplete_total} posting(s) provided only a single salary bound (min or max) "
            "rather than a complete range."
        )

    for currency_key in sorted(grouped_by_currency.keys()):
        items = grouped_by_currency[currency_key]
        confirmed_items = [p for p in items if p.salary_is_predicted is False]
        predicted_items = [p for p in items if p.salary_is_predicted is True]
        unspecified_items = [p for p in items if p.salary_is_predicted is None]

        notes: list[str] = []
        if len(items) < 5:
            notes.append(
                f"Small sample size ({len(items)} posting(s) in {currency_key}); "
                "salary range distribution buckets omitted as statistically unreliable."
            )
        if predicted_items and confirmed_items:
            notes.append(
                f"Separated {len(confirmed_items)} confirmed posting(s) from "
                f"{len(predicted_items)} predicted posting(s)."
            )
        elif predicted_items and not confirmed_items:
            notes.append(
                f"Contains {len(predicted_items)} predicted salary posting(s) and 0 confirmed."
            )
        if unspecified_items:
            notes.append(
                f"{len(unspecified_items)} posting(s) omitted the salary_is_predicted flag."
            )

        currency_stats.append(
            CurrencySalaryStats(
                currency=currency_key,
                posting_count=len(items),
                confirmed_count=len(confirmed_items),
                predicted_count=len(predicted_items),
                unspecified_status_count=len(unspecified_items),
                confirmed_stats=_summarize_salary_group(confirmed_items),
                predicted_stats=_summarize_salary_group(predicted_items),
                unspecified_status_stats=_summarize_salary_group(unspecified_items),
                notes=notes,
            )
        )

    confidence_basis = confirmed_total if confirmed_total > 0 else with_salary
    confidence = _confidence_for_sample(confidence_basis)
    if 0 < with_salary < 10:
        warnings.append(
            f"Small salary sample size ({with_salary} posting(s) with salary out of {total}); "
            "interpret benchmarks with caution."
        )

    return SalaryAnalysisResult(
        total_postings=total,
        postings_with_salary=with_salary,
        postings_without_salary=without_salary,
        salary_disclosure_rate_pct=disclosure_pct,
        confirmed_salary_postings=confirmed_total,
        predicted_salary_postings=predicted_total,
        unspecified_salary_flag_postings=unspecified_flag_total,
        incomplete_range_postings=incomplete_total,
        currencies_detected=sorted(grouped_by_currency.keys()),
        by_currency=currency_stats,
        methodology=_METHODOLOGY,
        warnings=warnings,
        confidence_indicator=confidence,
    )
