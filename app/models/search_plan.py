"""Pydantic model for the structured Adzuna-ready search plan."""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


def _dedupe_clean_list(values: list[str] | None) -> list[str]:
    """Strip whitespace and deduplicate string lists while preserving order."""
    if not values:
        return []
    seen: set[str] = set()
    result: list[str] = []
    for item in values:
        cleaned = str(item).strip()
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            result.append(cleaned)
    return result


class SearchPlan(BaseModel):
    """Structured search plan prepared for downstream job-market connectors."""

    primary_job_title: str = Field(..., min_length=2, max_length=120)
    alternative_job_titles: list[str] = Field(default_factory=list)
    locations: list[str] = Field(default_factory=list, min_length=1)
    search_keywords: list[str] = Field(default_factory=list)
    seniority: str | None = Field(default=None, max_length=60)
    work_mode: str | None = Field(default=None, max_length=40)
    currency: str | None = Field(default=None, max_length=12)
    search_rationale: str = Field(..., min_length=5, max_length=800)

    @field_validator("primary_job_title", "search_rationale", mode="before")
    @classmethod
    def _strip_required_text(cls, value: str) -> str:
        cleaned = str(value).strip() if value is not None else ""
        if not cleaned:
            raise ValueError("Field cannot be empty.")
        return cleaned

    @field_validator(
        "alternative_job_titles",
        "locations",
        "search_keywords",
        mode="before",
    )
    @classmethod
    def _clean_string_lists(cls, value: list[str] | None) -> list[str]:
        return _dedupe_clean_list(value)

    @field_validator("seniority", "work_mode", "currency", mode="before")
    @classmethod
    def _normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None
