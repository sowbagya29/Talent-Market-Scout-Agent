"""Unit tests for JobPosting normalization and validation."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.models.job_posting import JobPosting


def test_job_posting_from_valid_adzuna_record() -> None:
    """Valid Adzuna record should normalize all nested and scalar fields cleanly."""
    raw = {
        "id": "482910234",
        "title": "  Senior Python   Developer  ",
        "description": "Build distributed backend APIs in Python.",
        "redirect_url": "https://www.adzuna.in/land/ad/482910234",
        "created": "2026-12-01T10:30:00Z",
        "salary_min": 1800000,
        "salary_max": 2600000,
        "salary_currency": "inr",
        "salary_is_predicted": "0",
        "contract_type": "permanent",
        "contract_time": "full_time",
        "company": {"display_name": "Acme Cloud Pvt Ltd"},
        "location": {
            "display_name": "Bengaluru, Karnataka",
            "area": ["India", "Karnataka", "Bengaluru"],
        },
        "category": {"label": "IT Jobs", "tag": "it-jobs"},
    }

    posting = JobPosting.from_adzuna_result(raw, country="in")

    assert posting is not None
    assert posting.job_id == "482910234"
    assert posting.title == "Senior Python Developer"
    assert posting.company == "Acme Cloud Pvt Ltd"
    assert posting.location == "Bengaluru, Karnataka"
    assert posting.redirect_url == "https://www.adzuna.in/land/ad/482910234"
    assert posting.created_at == datetime(2026, 12, 1, 10, 30, 0, tzinfo=UTC)
    assert posting.salary_min == 1800000.0
    assert posting.salary_max == 2600000.0
    assert posting.salary_currency == "INR"
    assert posting.salary_is_predicted is False
    assert posting.contract_type == "permanent"
    assert posting.contract_time == "full_time"
    assert posting.category == "IT Jobs"
    assert posting.source == "adzuna"
    assert posting.country == "in"
    assert posting.location_areas == ["India", "Karnataka", "Bengaluru"]


def test_job_posting_missing_company_salary_and_optional_fields() -> None:
    """Missing optional fields must stay None and never be fabricated."""
    raw = {
        "id": "9001",
        "title": "Python Developer",
        "company": {"display_name": "   "},
        "location": {},
        "description": "",
        "contract_type": " ",
    }

    posting = JobPosting.from_adzuna_result(raw, country="in")

    assert posting is not None
    assert posting.company is None
    assert posting.location is None
    assert posting.description is None
    assert posting.salary_min is None
    assert posting.salary_max is None
    assert posting.salary_currency is None
    assert posting.contract_type is None
    assert posting.redirect_url is None
    assert posting.created_at is None


def test_job_posting_invalid_and_missing_urls() -> None:
    """Direct construction rejects invalid URLs; API normalization drops invalid URLs safely."""
    with pytest.raises(ValidationError):
        JobPosting(title="Backend Engineer", redirect_url="ftp://invalid-scheme.example.com")

    with pytest.raises(ValidationError):
        JobPosting(title="Backend Engineer", redirect_url="not-a-valid-url")

    normalized = JobPosting.from_adzuna_result(
        {"title": "Backend Engineer", "redirect_url": "javascript:alert(1)"}
    )
    assert normalized is not None
    assert normalized.redirect_url is None


def test_job_posting_handles_unexpected_api_values() -> None:
    """Unexpected API values (swapped salaries, bad dates, non-dict records) are handled safely."""
    assert JobPosting.from_adzuna_result("not-a-dict") is None  # type: ignore[arg-type]
    assert JobPosting.from_adzuna_result({"id": "1", "title": "   "}) is None

    posting = JobPosting.from_adzuna_result(
        {
            "id": 12345,
            "title": "Data Engineer",
            "created": "not-an-iso-date",
            "salary_min": 2500000,
            "salary_max": 1800000,
            "location": {"area": ["India", "Telangana", "Hyderabad"]},
            "category": {"tag": "it-jobs"},
        }
    )

    assert posting is not None
    assert posting.job_id == "12345"
    assert posting.created_at is None
    assert posting.salary_min == 1800000.0
    assert posting.salary_max == 2500000.0
    assert posting.location == "Hyderabad, Telangana, India"
    assert posting.category == "it-jobs"
