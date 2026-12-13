"""Typed LangGraph state definition for the Talent Market Scout agent."""

from __future__ import annotations

from typing import Literal, NotRequired, TypedDict

from app.models.clarification import ClarificationQuestion
from app.models.hiring_request import HiringRequestDraft
from app.models.job_posting import JobPosting, JobSearchSummary, SearchExecutionStatus
from app.models.market_analysis import MarketAnalysisResult
from app.models.market_report import MarketReport
from app.models.search_plan import SearchPlan

ExecutionStatus = Literal[
    "initialized",
    "intake_complete",
    "clarification_needed",
    "clarified",
    "planned",
    "jobs_retrieved",
    "analyzed",
    "completed",
    "failed",
]

StageStatus = Literal["not_started", "completed", "failed", "skipped"]

LLMMode = Literal["openai", "deterministic_fallback"]


class AgentState(TypedDict):
    """Serializable state carried across LangGraph nodes and checkpoints."""

    research_id: NotRequired[str]
    original_request: HiringRequestDraft
    request: NotRequired[HiringRequestDraft]
    clarification_questions: NotRequired[list[ClarificationQuestion]]
    user_answers: NotRequired[dict[str, str]]
    clarification_round: NotRequired[int]
    max_clarification_rounds: NotRequired[int]
    is_request_clear: NotRequired[bool]
    assessment_reasoning: NotRequired[str]
    search_plan: NotRequired[SearchPlan | None]
    retrieved_jobs: NotRequired[list[JobPosting]]
    search_metadata: NotRequired[JobSearchSummary | None]
    search_status: NotRequired[SearchExecutionStatus]
    search_errors: NotRequired[list[str]]
    market_analysis: NotRequired[MarketAnalysisResult | None]
    market_report: NotRequired[MarketReport | None]
    analysis_status: NotRequired[StageStatus]
    report_status: NotRequired[StageStatus]
    save_report_files: NotRequired[bool]
    reports_dir: NotRequired[str | None]
    execution_status: NotRequired[ExecutionStatus]
    errors: NotRequired[list[str]]
    warnings: NotRequired[list[str]]
    run_notes: NotRequired[list[str]]
    llm_mode: NotRequired[LLMMode]
