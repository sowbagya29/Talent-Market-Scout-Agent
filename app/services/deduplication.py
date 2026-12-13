"""Deterministic deduplication for normalized JobPosting records."""

from __future__ import annotations

from urllib.parse import urlparse

from app.models.job_posting import JobPosting


def _normalize_text(value: str | None) -> str:
    """Normalize text for case-insensitive deterministic key matching."""
    if not value:
        return ""
    return " ".join(value.strip().lower().split())


def _normalize_url(url: str | None) -> str:
    """Normalize redirect URLs so trailing slashes or casing do not mask duplicates."""
    if not url:
        return ""
    parsed = urlparse(url.strip())
    if not parsed.scheme or not parsed.netloc:
        return url.strip().lower()
    path = parsed.path.rstrip("/")
    query = f"?{parsed.query}" if parsed.query else ""
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}{path}{query}"


def _completeness_score(posting: JobPosting) -> tuple[int, int]:
    """Score record completeness to retain the richest duplicate posting."""
    optional_fields = (
        posting.job_id,
        posting.company,
        posting.location,
        posting.description,
        posting.redirect_url,
        posting.created_at,
        posting.salary_min,
        posting.salary_max,
        posting.salary_currency,
        posting.contract_type,
        posting.contract_time,
        posting.category,
        posting.country,
        posting.salary_is_predicted,
    )
    populated_count = sum(1 for field in optional_fields if field is not None)
    if posting.location_areas:
        populated_count += 1
    description_len = len(posting.description) if posting.description else 0
    return populated_count, description_len


def build_deduplication_key(posting: JobPosting) -> tuple[str, ...]:
    """Build the deterministic deduplication key for a JobPosting.

    Uses the Adzuna job ID as primary key when present; falls back to a normalized
    tuple of (title, company, location, redirect_url) when job_id is missing.
    """
    if posting.job_id:
        return ("id", posting.job_id.strip().lower())

    return (
        "fallback",
        _normalize_text(posting.title),
        _normalize_text(posting.company),
        _normalize_text(posting.location),
        _normalize_url(posting.redirect_url),
    )


def _merge_duplicates(existing: JobPosting, candidate: JobPosting) -> JobPosting:
    """Return the more complete JobPosting while preserving original job_id if available."""
    winner, loser = (
        (candidate, existing)
        if _completeness_score(candidate) > _completeness_score(existing)
        else (existing, candidate)
    )

    merged_data = winner.model_dump()
    loser_data = loser.model_dump()

    for field_name, loser_val in loser_data.items():
        winner_val = merged_data.get(field_name)
        if winner_val is None and loser_val is not None:
            merged_data[field_name] = loser_val
        elif field_name == "location_areas" and not winner_val and loser_val:
            merged_data[field_name] = loser_val

    if existing.job_id and not merged_data.get("job_id"):
        merged_data["job_id"] = existing.job_id

    return JobPosting.model_validate(merged_data)


def deduplicate_postings(postings: list[JobPosting]) -> tuple[list[JobPosting], int]:
    """Deduplicate JobPosting records deterministically while preserving order.

    Returns (deduplicated_postings, duplicates_removed).
    """
    ordered_keys: list[tuple[str, ...]] = []
    records_by_key: dict[tuple[str, ...], JobPosting] = {}
    duplicates_removed = 0

    for posting in postings:
        key = build_deduplication_key(posting)
        if key not in records_by_key:
            ordered_keys.append(key)
            records_by_key[key] = posting
        else:
            duplicates_removed += 1
            records_by_key[key] = _merge_duplicates(records_by_key[key], posting)

    return [records_by_key[key] for key in ordered_keys], duplicates_removed
