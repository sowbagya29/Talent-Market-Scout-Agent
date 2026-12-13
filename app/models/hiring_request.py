"""Pydantic model for preliminary hiring-request form drafts."""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class HiringRequestDraft(BaseModel):
    """Structured representation of a preliminary hiring-request input."""

    job_title: str = Field(..., min_length=2, max_length=120)
    location: str = Field(..., min_length=2, max_length=120)
    seniority: str | None = Field(default=None, max_length=60)
    work_mode: str | None = Field(default=None, max_length=40)
    currency: str | None = Field(default=None, max_length=12)
    additional_requirements: str | None = Field(default=None, max_length=500)

    @field_validator("job_title", "location", mode="before")
    @classmethod
    def _strip_required_text(cls, value: str) -> str:
        cleaned = str(value).strip() if value is not None else ""
        if not cleaned:
            raise ValueError("This field is required.")
        return cleaned

    @field_validator("seniority", "work_mode", "currency", "additional_requirements", mode="before")
    @classmethod
    def _normalize_optional_choice(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = str(value).strip()
        if not cleaned or cleaned.lower() == "unspecified":
            return None
        return cleaned
