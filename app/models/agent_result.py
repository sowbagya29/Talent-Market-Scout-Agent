"""Typed result contract for invoking and resuming the LangGraph workflow."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.models.clarification import ClarificationInterruptPayload
from app.models.hiring_request import HiringRequestDraft
from app.models.job_posting import JobPosting, JobSearchSummary, SearchExecutionStatus
from app.models.market_analysis import MarketAnalysisResult
from app.models.market_report import MarketReport
from app.models.search_plan import SearchPlan

WorkflowOutcome = Literal["completed", "interrupted", "error"]


class AgentExecutionResult(BaseModel):
    """Structured response returned by workflow invocation and resume helpers."""

    thread_id: str
    research_id: str | None = None
    status: WorkflowOutcome
    original_request: HiringRequestDraft | None = None
    request: HiringRequestDraft | None = None
    interrupt_payload: ClarificationInterruptPayload | None = None
    search_plan: SearchPlan | None = None
    retrieved_jobs: list[JobPosting] = Field(default_factory=list)
    search_metadata: JobSearchSummary | None = None
    search_status: SearchExecutionStatus = "not_started"
    search_errors: list[str] = Field(default_factory=list)
    market_analysis: MarketAnalysisResult | None = None
    market_report: MarketReport | None = None
    analysis_status: str = "not_started"
    report_status: str = "not_started"
    user_answers: dict[str, str] = Field(default_factory=dict)
    clarification_round: int = 0
    execution_status: str = "initialized"
    llm_mode: str = "deterministic_fallback"
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    run_notes: list[str] = Field(default_factory=list)
