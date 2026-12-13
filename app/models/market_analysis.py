"""Pydantic v2 models for salary, skill, demand, and reliability market analysis."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

ConfidenceIndicator = Literal["insufficient", "low", "moderate", "high"]

SkillCategory = Literal[
    "programming_languages",
    "frameworks_and_libraries",
    "databases",
    "cloud_platforms",
    "devops_tools",
    "ai_and_data",
    "other_technical",
]


class SalaryBucket(BaseModel):
    """Histogram bucket representing observed salary distribution within one currency."""

    range_label: str
    min_bound: float
    max_bound: float
    posting_count: int = Field(..., ge=0)


class SalaryMetricSummary(BaseModel):
    """Statistical summary for a homogeneous salary group (same currency and status)."""

    sample_size: int = Field(..., ge=0)
    min_salary: float | None = Field(default=None, ge=0)
    max_salary: float | None = Field(default=None, ge=0)
    average_salary: float | None = Field(default=None, ge=0)
    median_salary: float | None = Field(default=None, ge=0)
    incomplete_range_count: int = Field(default=0, ge=0)
    distribution_buckets: list[SalaryBucket] = Field(default_factory=list)


class CurrencySalaryStats(BaseModel):
    """Salary statistics scoped to a single currency, preserving actual vs predicted split."""

    currency: str
    posting_count: int = Field(..., ge=0)
    confirmed_count: int = Field(default=0, ge=0)
    predicted_count: int = Field(default=0, ge=0)
    unspecified_status_count: int = Field(default=0, ge=0)
    confirmed_stats: SalaryMetricSummary | None = None
    predicted_stats: SalaryMetricSummary | None = None
    unspecified_status_stats: SalaryMetricSummary | None = None
    notes: list[str] = Field(default_factory=list)


class SalaryAnalysisResult(BaseModel):
    """Complete salary benchmark and disclosure analysis across retrieved postings."""

    total_postings: int = Field(..., ge=0)
    postings_with_salary: int = Field(default=0, ge=0)
    postings_without_salary: int = Field(default=0, ge=0)
    salary_disclosure_rate_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    confirmed_salary_postings: int = Field(default=0, ge=0)
    predicted_salary_postings: int = Field(default=0, ge=0)
    unspecified_salary_flag_postings: int = Field(default=0, ge=0)
    incomplete_range_postings: int = Field(default=0, ge=0)
    currencies_detected: list[str] = Field(default_factory=list)
    by_currency: list[CurrencySalaryStats] = Field(default_factory=list)
    methodology: str
    warnings: list[str] = Field(default_factory=list)
    confidence_indicator: ConfidenceIndicator = "insufficient"


class SkillDemandItem(BaseModel):
    """Posting-level frequency and share for a normalized technical skill."""

    skill: str
    category: SkillCategory
    posting_count: int = Field(..., ge=1)
    demand_pct: float = Field(..., ge=0.0, le=100.0)
    rank: int = Field(..., ge=1)


class CategorySkillSummary(BaseModel):
    """Aggregated skill demand grouped by technical category."""

    category: SkillCategory
    label: str
    unique_skills_count: int = Field(default=0, ge=0)
    top_skills: list[SkillDemandItem] = Field(default_factory=list)


class SkillAnalysisResult(BaseModel):
    """Deterministic skill extraction and ranking across job postings."""

    total_postings: int = Field(..., ge=0)
    postings_with_extracted_skills: int = Field(default=0, ge=0)
    postings_without_descriptions: int = Field(default=0, ge=0)
    total_unique_skills: int = Field(default=0, ge=0)
    top_skills: list[SkillDemandItem] = Field(default_factory=list)
    by_category: list[CategorySkillSummary] = Field(default_factory=list)
    methodology: str
    warnings: list[str] = Field(default_factory=list)
    confidence_indicator: ConfidenceIndicator = "insufficient"


class FrequencyEntry(BaseModel):
    """Frequency count and percentage share for categorical demand distributions."""

    label: str
    count: int = Field(..., ge=0)
    percentage: float = Field(default=0.0, ge=0.0, le=100.0)


class DemandAnalysisResult(BaseModel):
    """Job title, location, seniority, work-mode, and employer demand distribution."""

    total_postings: int = Field(..., ge=0)
    top_job_titles: list[FrequencyEntry] = Field(default_factory=list)
    alternative_title_patterns: list[FrequencyEntry] = Field(default_factory=list)
    location_demand: list[FrequencyEntry] = Field(default_factory=list)
    seniority_distribution: list[FrequencyEntry] = Field(default_factory=list)
    work_mode_distribution: list[FrequencyEntry] = Field(default_factory=list)
    top_employers: list[FrequencyEntry] = Field(default_factory=list)
    undisclosed_employer_count: int = Field(default=0, ge=0)
    undisclosed_location_count: int = Field(default=0, ge=0)
    methodology: str
    warnings: list[str] = Field(default_factory=list)
    confidence_indicator: ConfidenceIndicator = "insufficient"


class MarketAnalysisResult(BaseModel):
    """Aggregated market intelligence analysis with explicit reliability metadata."""

    sample_size: int = Field(..., ge=0)
    data_coverage_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    salary_analysis: SalaryAnalysisResult
    skill_analysis: SkillAnalysisResult
    demand_analysis: DemandAnalysisResult
    overall_confidence: ConfidenceIndicator = "insufficient"
    reliability_summary: str
    missing_data_summary: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    methodology_notes: list[str] = Field(default_factory=list)
