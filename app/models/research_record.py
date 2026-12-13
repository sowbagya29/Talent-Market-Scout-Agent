"""Pydantic v2 models for persisted SQLite research runs and summaries."""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel, Field

from app.models.hiring_request import HiringRequestDraft
from app.models.job_posting import JobPosting
from app.models.market_analysis import MarketAnalysisResult
from app.models.market_report import MarketReport
from app.models.search_plan import SearchPlan


class ResearchRecordSummary(BaseModel):
    """Lightweight summary row for research history tables and dashboard metrics."""

    research_id: str
    thread_id: str
    job_title: str
    location: str
    workflow_status: str
    execution_status: str
    search_status: str
    analysis_status: str
    report_status: str
    jobs_count: int = Field(default=0, ge=0)
    has_report: bool = False
    is_corrupted: bool = False
    created_at: datetime
    updated_at: datetime


class ResearchRecord(BaseModel):
    """Complete persisted snapshot of a talent market research run."""

    research_id: str
    thread_id: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    workflow_status: str
    execution_status: str
    search_status: str = "not_started"
    analysis_status: str = "not_started"
    report_status: str = "not_started"
    original_request: HiringRequestDraft
    request: HiringRequestDraft | None = None
    search_plan: SearchPlan | None = None
    retrieved_jobs: list[JobPosting] = Field(default_factory=list)
    market_analysis: MarketAnalysisResult | None = None
    market_report: MarketReport | None = None
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    is_corrupted: bool = False
