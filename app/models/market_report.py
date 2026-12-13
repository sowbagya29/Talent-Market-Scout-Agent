"""Pydantic v2 models for structured and Markdown market intelligence reports."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.models.market_analysis import (
    FrequencyEntry,
    SalaryAnalysisResult,
    SkillDemandItem,
)


class ReportScope(BaseModel):
    """Search criteria and retrieval scope attached to a generated MarketReport."""

    primary_job_title: str
    alternative_job_titles: list[str] = Field(default_factory=list)
    locations: list[str] = Field(default_factory=list)
    seniority: str | None = None
    work_mode: str | None = None
    currency: str | None = None
    country: str = "in"
    search_keywords: list[str] = Field(default_factory=list)
    search_rationale: str = ""
    search_status: str = "not_started"
    sample_size: int = Field(default=0, ge=0)


class ReportSourceLink(BaseModel):
    """Reference link to an observed job posting included in the analysis."""

    job_id: str | None = None
    title: str
    company: str | None = None
    location: str | None = None
    redirect_url: str | None = None


class ReportNarrativePayload(BaseModel):
    """Structured narrative sections generated via OpenAI or deterministic fallback."""

    executive_summary: str = Field(..., min_length=10)
    job_market_demand: str = Field(..., min_length=10)
    seniority_and_work_mode_insights: str = Field(..., min_length=10)
    key_findings: list[str] = Field(default_factory=list, min_length=1)


class MarketReport(BaseModel):
    """Complete 13-section talent market intelligence report."""

    report_id: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    executive_summary: str
    research_scope: ReportScope
    job_market_demand: str
    top_hiring_employers: list[FrequencyEntry] = Field(default_factory=list)
    location_wise_demand: list[FrequencyEntry] = Field(default_factory=list)
    salary_benchmarks: SalaryAnalysisResult
    salary_disclosure_rate_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    in_demand_skills: list[SkillDemandItem] = Field(default_factory=list)
    seniority_and_work_mode_insights: str
    key_findings: list[str] = Field(default_factory=list)
    data_limitations: list[str] = Field(default_factory=list)
    research_methodology: str
    sources: list[ReportSourceLink] = Field(default_factory=list)
    unsupported_or_unavailable_metrics: list[str] = Field(default_factory=list)
    generation_mode: Literal["openai", "deterministic_fallback"] = "deterministic_fallback"
    warnings: list[str] = Field(default_factory=list)
    markdown_content: str = ""
    markdown_path: str | None = None
    json_path: str | None = None
