"""Pydantic v2 models for normalized job postings and Adzuna search responses."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator


def _clean_optional_str(value: Any) -> str | None:
    """Normalize empty/whitespace strings and non-string blanks to None."""
    if value is None:
        return None
    cleaned = " ".join(str(value).split())
    return cleaned or None


def _is_valid_http_url(url: str) -> bool:
    """Return True when the string is a valid HTTP or HTTPS URL with a network location."""
    parsed = urlparse(url)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _parse_optional_float(value: Any) -> float | None:
    """Parse non-negative numeric salary values safely without fabricating data."""
    if value is None or isinstance(value, bool):
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if numeric < 0:
        return None
    return numeric


def _parse_optional_datetime(value: Any) -> datetime | None:
    """Parse ISO-8601 timestamps safely, returning None on invalid inputs."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    cleaned = str(value).strip()
    if not cleaned:
        return None
    normalized = cleaned.replace("Z", "+00:00") if cleaned.endswith("Z") else cleaned
    try:
        return datetime.fromisoformat(normalized)
    except ValueError:
        return None


class JobPosting(BaseModel):
    """Normalized representation of a job posting retrieved from external job APIs."""

    job_id: str | None = Field(default=None, max_length=120)
    title: str = Field(..., min_length=1, max_length=300)
    company: str | None = Field(default=None, max_length=200)
    location: str | None = Field(default=None, max_length=250)
    description: str | None = Field(default=None)
    redirect_url: str | None = Field(default=None, max_length=2000)
    created_at: datetime | None = Field(default=None)
    salary_min: float | None = Field(default=None, ge=0)
    salary_max: float | None = Field(default=None, ge=0)
    salary_currency: str | None = Field(default=None, max_length=12)
    contract_type: str | None = Field(default=None, max_length=80)
    contract_time: str | None = Field(default=None, max_length=80)
    category: str | None = Field(default=None, max_length=150)
    source: str = Field(default="adzuna", min_length=1, max_length=50)
    country: str | None = Field(default=None, max_length=8)
    salary_is_predicted: bool | None = Field(default=None)
    location_areas: list[str] = Field(default_factory=list)

    @field_validator("title", mode="before")
    @classmethod
    def _validate_title(cls, value: Any) -> str:
        cleaned = _clean_optional_str(value)
        if not cleaned:
            raise ValueError("Job posting title cannot be empty.")
        return cleaned

    @field_validator(
        "job_id",
        "company",
        "location",
        "description",
        "contract_type",
        "contract_time",
        "category",
        mode="before",
    )
    @classmethod
    def _normalize_optional_strings(cls, value: Any) -> str | None:
        return _clean_optional_str(value)

    @field_validator("salary_currency", mode="before")
    @classmethod
    def _normalize_currency(cls, value: Any) -> str | None:
        cleaned = _clean_optional_str(value)
        return cleaned.upper() if cleaned else None

    @field_validator("country", mode="before")
    @classmethod
    def _normalize_country(cls, value: Any) -> str | None:
        cleaned = _clean_optional_str(value)
        return cleaned.lower() if cleaned else None

    @field_validator("redirect_url", mode="before")
    @classmethod
    def _validate_redirect_url(cls, value: Any) -> str | None:
        cleaned = _clean_optional_str(value)
        if cleaned is None:
            return None
        if not _is_valid_http_url(cleaned):
            raise ValueError(f"Invalid redirect_url: {cleaned!r}")
        return cleaned

    @field_validator("created_at", mode="before")
    @classmethod
    def _validate_created_at(cls, value: Any) -> datetime | None:
        if value is None:
            return None
        if isinstance(value, datetime):
            return value
        cleaned = _clean_optional_str(value)
        if cleaned is None:
            return None
        parsed = _parse_optional_datetime(cleaned)
        if parsed is None:
            raise ValueError(f"Invalid created_at timestamp: {cleaned!r}")
        return parsed

    @classmethod
    def from_adzuna_result(
        cls,
        raw: dict[str, Any],
        *,
        country: str | None = None,
    ) -> JobPosting | None:
        """Normalize a raw Adzuna job JSON object safely without fabricating missing fields.

        Returns None when the record is not a mapping or lacks a usable job title.
        """
        if not isinstance(raw, dict):
            return None

        title = _clean_optional_str(raw.get("title"))
        if not title:
            return None

        raw_company = raw.get("company")
        company_name = (
            _clean_optional_str(raw_company.get("display_name"))
            if isinstance(raw_company, dict)
            else _clean_optional_str(raw_company)
        )

        raw_location = raw.get("location")
        location_areas: list[str] = []
        if isinstance(raw_location, dict):
            raw_area = raw_location.get("area")
            if isinstance(raw_area, list):
                location_areas = [
                    item
                    for item in (_clean_optional_str(part) for part in raw_area)
                    if item is not None
                ]
            location_name = _clean_optional_str(raw_location.get("display_name")) or (
                ", ".join(reversed(location_areas)) if location_areas else None
            )
        else:
            location_name = _clean_optional_str(raw_location)

        raw_category = raw.get("category")
        category_name = (
            _clean_optional_str(raw_category.get("label") or raw_category.get("tag"))
            if isinstance(raw_category, dict)
            else _clean_optional_str(raw_category)
        )

        raw_url = _clean_optional_str(raw.get("redirect_url"))
        safe_url = raw_url if raw_url and _is_valid_http_url(raw_url) else None

        safe_created = _parse_optional_datetime(raw.get("created"))

        salary_min = _parse_optional_float(raw.get("salary_min"))
        salary_max = _parse_optional_float(raw.get("salary_max"))
        if salary_min is not None and salary_max is not None and salary_max < salary_min:
            salary_min, salary_max = salary_max, salary_min

        raw_predicted = raw.get("salary_is_predicted")
        salary_predicted: bool | None = None
        if raw_predicted is not None:
            if isinstance(raw_predicted, bool):
                salary_predicted = raw_predicted
            elif str(raw_predicted).strip() in {"1", "true", "True"}:
                salary_predicted = True
            elif str(raw_predicted).strip() in {"0", "false", "False"}:
                salary_predicted = False

        return cls(
            job_id=_clean_optional_str(raw.get("id")),
            title=title,
            company=company_name,
            location=location_name,
            description=_clean_optional_str(raw.get("description")),
            redirect_url=safe_url,
            created_at=safe_created,
            salary_min=salary_min,
            salary_max=salary_max,
            salary_currency=_clean_optional_str(raw.get("salary_currency")),
            contract_type=_clean_optional_str(raw.get("contract_type")),
            contract_time=_clean_optional_str(raw.get("contract_time")),
            category=category_name,
            source="adzuna",
            country=country,
            salary_is_predicted=salary_predicted,
            location_areas=location_areas,
        )


SortOrder = Literal["relevance", "date", "salary"]
SearchExecutionStatus = Literal[
    "not_started",
    "success",
    "empty",
    "partial_failure",
    "failed",
    "skipped",
]


class AdzunaSearchPageResponse(BaseModel):
    """Normalized page response returned by the Adzuna Jobs API client."""

    country: str
    page: int = Field(..., ge=1)
    results_per_page: int = Field(..., ge=1, le=50)
    total_count: int = Field(default=0, ge=0)
    raw_result_count: int = Field(default=0, ge=0)
    jobs: list[JobPosting] = Field(default_factory=list)


class SearchQueryMetadata(BaseModel):
    """Execution telemetry for a single planned search query across paginated requests."""

    query: str
    location: str | None = None
    country: str
    pages_requested: int = Field(default=0, ge=0)
    pages_fetched: int = Field(default=0, ge=0)
    results_received: int = Field(default=0, ge=0)
    status: Literal["success", "empty", "partial_failure", "failed"] = "success"
    error: str | None = None


class JobSearchSummary(BaseModel):
    """Aggregated retrieval summary produced by the job search service."""

    postings: list[JobPosting] = Field(default_factory=list)
    raw_count: int = Field(default=0, ge=0)
    deduplicated_count: int = Field(default=0, ge=0)
    duplicates_removed: int = Field(default=0, ge=0)
    queries_executed: list[SearchQueryMetadata] = Field(default_factory=list)
    status: SearchExecutionStatus = "not_started"
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
