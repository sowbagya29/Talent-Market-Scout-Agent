"""Conditional routing functions for the Talent Market Scout StateGraph."""

from __future__ import annotations

from typing import Literal

from app.agent.state import AgentState


def route_after_intake(state: AgentState) -> Literal["assess_request_clarity", "end"]:
    """Route to clarity assessment unless intake validation failed."""
    if state.get("errors") or state.get("execution_status") == "failed":
        return "end"
    return "assess_request_clarity"


def route_after_clarity(
    state: AgentState,
) -> Literal["plan_search", "clarify_request", "end"]:
    """Route clear or max-round-capped requests to search planning; ambiguous to clarify."""
    if state.get("errors") or state.get("execution_status") == "failed":
        return "end"
    if state.get("is_request_clear"):
        return "plan_search"

    current_round = state.get("clarification_round", 0)
    max_rounds = state.get("max_clarification_rounds", 2)
    if current_round < max_rounds:
        return "clarify_request"

    return "plan_search"


def route_after_clarification(
    state: AgentState,
) -> Literal["assess_request_clarity", "end"]:
    """Reassess the updated request after clarification unless resume validation failed."""
    if state.get("errors") or state.get("execution_status") == "failed":
        return "end"
    return "assess_request_clarity"


def route_after_retrieval(
    state: AgentState,
) -> Literal["analyze_market", "end"]:
    """Continue to market analysis unless total retrieval failure halted the run."""
    if state.get("search_status") == "failed" or state.get("execution_status") == "failed":
        return "end"
    return "analyze_market"


def route_after_analysis(
    state: AgentState,
) -> Literal["generate_report", "end"]:
    """Continue to report generation unless market analysis failed."""
    if state.get("analysis_status") == "failed" or state.get("market_analysis") is None:
        return "end"
    return "generate_report"
