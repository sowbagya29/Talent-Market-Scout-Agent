"""LangGraph StateGraph construction and checkpoint compilation."""

from __future__ import annotations

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agent.nodes import (
    analyze_market_node,
    assess_request_clarity,
    clarify_request,
    generate_report_node,
    intake_request,
    plan_search,
    retrieve_jobs,
)
from app.agent.routing import (
    route_after_analysis,
    route_after_clarification,
    route_after_clarity,
    route_after_intake,
    route_after_retrieval,
)
from app.agent.state import AgentState

_ALLOWED_MSGPACK_MODULES: tuple[tuple[str, str], ...] = (
    ("app.models.hiring_request", "HiringRequestDraft"),
    ("app.models.clarification", "ClarificationQuestion"),
    ("app.models.clarification", "ClarificationAssessment"),
    ("app.models.clarification", "ClarificationInterruptPayload"),
    ("app.models.search_plan", "SearchPlan"),
    ("app.models.job_posting", "JobPosting"),
    ("app.models.job_posting", "SearchQueryMetadata"),
    ("app.models.job_posting", "JobSearchSummary"),
    ("app.models.market_analysis", "SalaryBucket"),
    ("app.models.market_analysis", "SalaryMetricSummary"),
    ("app.models.market_analysis", "CurrencySalaryStats"),
    ("app.models.market_analysis", "SalaryAnalysisResult"),
    ("app.models.market_analysis", "SkillDemandItem"),
    ("app.models.market_analysis", "CategorySkillSummary"),
    ("app.models.market_analysis", "SkillAnalysisResult"),
    ("app.models.market_analysis", "FrequencyEntry"),
    ("app.models.market_analysis", "DemandAnalysisResult"),
    ("app.models.market_analysis", "MarketAnalysisResult"),
    ("app.models.market_report", "ReportScope"),
    ("app.models.market_report", "ReportSourceLink"),
    ("app.models.market_report", "ReportNarrativePayload"),
    ("app.models.market_report", "MarketReport"),
)


def build_checkpointer() -> InMemorySaver:
    """Create an InMemorySaver configured with an explicit Pydantic model allowlist."""
    serializer = JsonPlusSerializer(allowed_msgpack_modules=_ALLOWED_MSGPACK_MODULES)
    return InMemorySaver(serde=serializer)


def build_agent_graph(
    checkpointer: BaseCheckpointSaver | None = None,
) -> CompiledStateGraph:
    """Build and compile the complete Talent Market Scout LangGraph workflow."""
    active_checkpointer = checkpointer if checkpointer is not None else build_checkpointer()

    builder = StateGraph(AgentState)
    builder.add_node("intake_request", intake_request)
    builder.add_node("assess_request_clarity", assess_request_clarity)
    builder.add_node("clarify_request", clarify_request)
    builder.add_node("plan_search", plan_search)
    builder.add_node("retrieve_jobs", retrieve_jobs)
    builder.add_node("analyze_market", analyze_market_node)
    builder.add_node("generate_report", generate_report_node)

    builder.add_edge(START, "intake_request")
    builder.add_conditional_edges(
        "intake_request",
        route_after_intake,
        {
            "assess_request_clarity": "assess_request_clarity",
            "end": END,
        },
    )
    builder.add_conditional_edges(
        "assess_request_clarity",
        route_after_clarity,
        {
            "plan_search": "plan_search",
            "clarify_request": "clarify_request",
            "end": END,
        },
    )
    builder.add_conditional_edges(
        "clarify_request",
        route_after_clarification,
        {
            "assess_request_clarity": "assess_request_clarity",
            "end": END,
        },
    )
    builder.add_edge("plan_search", "retrieve_jobs")
    builder.add_conditional_edges(
        "retrieve_jobs",
        route_after_retrieval,
        {
            "analyze_market": "analyze_market",
            "end": END,
        },
    )
    builder.add_conditional_edges(
        "analyze_market",
        route_after_analysis,
        {
            "generate_report": "generate_report",
            "end": END,
        },
    )
    builder.add_edge("generate_report", END)

    return builder.compile(checkpointer=active_checkpointer)
