"""Streamlit-independent invocation, resume, and checkpoint inspection helpers."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command
from pydantic import ValidationError

from app.agent.graph import build_agent_graph
from app.agent.state import AgentState
from app.models.agent_result import AgentExecutionResult
from app.models.clarification import ClarificationInterruptPayload
from app.models.hiring_request import HiringRequestDraft

_DEFAULT_GRAPH: CompiledStateGraph | None = None


def get_default_graph() -> CompiledStateGraph:
    """Return a shared compiled graph instance with persistent in-memory checkpointing."""
    global _DEFAULT_GRAPH
    if _DEFAULT_GRAPH is None:
        _DEFAULT_GRAPH = build_agent_graph()
    return _DEFAULT_GRAPH


def generate_thread_id() -> str:
    """Generate a unique thread identifier for a LangGraph checkpoint thread."""
    return f"tms-{uuid4().hex[:12]}"


def _extract_interrupt_payload(
    raw_output: dict[str, Any],
) -> ClarificationInterruptPayload | None:
    """Parse LangGraph __interrupt__ entries into a typed ClarificationInterruptPayload."""
    interrupts = raw_output.get("__interrupt__")
    if not interrupts:
        return None
    first = interrupts[0]
    raw_value = getattr(first, "value", first)
    return ClarificationInterruptPayload.model_validate(raw_value)


def _build_result_from_output(
    thread_id: str,
    raw_output: dict[str, Any],
) -> AgentExecutionResult:
    """Convert raw LangGraph invoke output into a typed AgentExecutionResult."""
    interrupt_payload = _extract_interrupt_payload(raw_output)
    errors = list(raw_output.get("errors", []))
    warnings = list(raw_output.get("warnings", []))

    if interrupt_payload is not None:
        status = "interrupted"
    elif errors or raw_output.get("execution_status") == "failed":
        status = "error"
    else:
        status = "completed"

    return AgentExecutionResult(
        thread_id=thread_id,
        research_id=raw_output.get("research_id") or thread_id,
        status=status,
        original_request=raw_output.get("original_request"),
        request=raw_output.get("request"),
        interrupt_payload=interrupt_payload,
        search_plan=raw_output.get("search_plan"),
        retrieved_jobs=list(raw_output.get("retrieved_jobs", [])),
        search_metadata=raw_output.get("search_metadata"),
        search_status=raw_output.get("search_status", "not_started"),
        search_errors=list(raw_output.get("search_errors", [])),
        market_analysis=raw_output.get("market_analysis"),
        market_report=raw_output.get("market_report"),
        analysis_status=str(raw_output.get("analysis_status", "not_started")),
        report_status=str(raw_output.get("report_status", "not_started")),
        user_answers=dict(raw_output.get("user_answers", {})),
        clarification_round=int(raw_output.get("clarification_round", 0)),
        execution_status=str(raw_output.get("execution_status", "initialized")),
        llm_mode=str(raw_output.get("llm_mode", "deterministic_fallback")),
        warnings=warnings,
        errors=errors,
        run_notes=list(raw_output.get("run_notes", [])),
    )


def _validate_resume_input(answers: Any) -> tuple[dict[str, str], str | None]:
    """Validate caller-supplied resume answers before invoking Command(resume=...)."""
    if not isinstance(answers, dict):
        return {}, "Invalid resume payload: answers must be a dictionary of field names to text."

    cleaned: dict[str, str] = {}
    for key, value in answers.items():
        if not isinstance(key, str) or not key.strip():
            return {}, "Invalid resume payload: all answer keys must be non-empty strings."
        if value is None or isinstance(value, (dict, list, tuple, set)):
            return {}, f"Invalid resume value for '{key}': expected a text response."
        text = str(value).strip()
        if text:
            cleaned[key.strip()] = text

    if not cleaned:
        return (
            {},
            "Invalid resume payload: at least one non-empty clarification answer is required.",
        )
    return cleaned, None


def start_research_workflow(
    request: HiringRequestDraft | dict[str, Any],
    *,
    thread_id: str | None = None,
    research_id: str | None = None,
    max_clarification_rounds: int = 2,
    save_report_files: bool = True,
    reports_dir: str | None = None,
    graph: CompiledStateGraph | None = None,
) -> AgentExecutionResult:
    """Start a talent market research workflow and return completion or interrupt state."""
    active_thread_id = (thread_id or "").strip() or generate_thread_id()
    active_research_id = (research_id or "").strip() or active_thread_id
    if max_clarification_rounds < 1:
        return AgentExecutionResult(
            thread_id=active_thread_id,
            research_id=active_research_id,
            status="error",
            execution_status="failed",
            errors=["max_clarification_rounds must be at least 1."],
        )

    try:
        validated_request = (
            request
            if isinstance(request, HiringRequestDraft)
            else HiringRequestDraft.model_validate(request)
        )
    except ValidationError as exc:
        return AgentExecutionResult(
            thread_id=active_thread_id,
            research_id=active_research_id,
            status="error",
            execution_status="failed",
            errors=[f"Invalid hiring request: {exc}"],
        )

    active_graph = graph if graph is not None else get_default_graph()
    initial_state: AgentState = {
        "research_id": active_research_id,
        "original_request": validated_request,
        "max_clarification_rounds": max_clarification_rounds,
        "save_report_files": save_report_files,
        "reports_dir": reports_dir,
    }
    config = {"configurable": {"thread_id": active_thread_id}}

    try:
        raw_output = active_graph.invoke(initial_state, config=config)
        return _build_result_from_output(active_thread_id, raw_output)
    except Exception as exc:
        return AgentExecutionResult(
            thread_id=active_thread_id,
            status="error",
            original_request=validated_request,
            execution_status="failed",
            errors=[f"Workflow execution failed ({type(exc).__name__}): {exc}"],
        )


def resume_research_workflow(
    thread_id: str,
    answers: Any,
    *,
    graph: CompiledStateGraph | None = None,
) -> AgentExecutionResult:
    """Resume a paused clarification workflow with Command(resume=answers)."""
    cleaned_thread_id = (thread_id or "").strip()
    if not cleaned_thread_id:
        return AgentExecutionResult(
            thread_id="",
            status="error",
            execution_status="failed",
            errors=["A valid thread_id is required to resume the workflow."],
        )

    cleaned_answers, validation_error = _validate_resume_input(answers)
    if validation_error is not None:
        return AgentExecutionResult(
            thread_id=cleaned_thread_id,
            status="error",
            execution_status="failed",
            errors=[validation_error],
        )

    active_graph = graph if graph is not None else get_default_graph()
    config = {"configurable": {"thread_id": cleaned_thread_id}}

    try:
        snapshot = active_graph.get_state(config)
    except Exception as exc:
        return AgentExecutionResult(
            thread_id=cleaned_thread_id,
            status="error",
            execution_status="failed",
            errors=[f"Checkpoint lookup failed ({type(exc).__name__}): {exc}"],
        )

    if snapshot is None or not snapshot.values:
        return AgentExecutionResult(
            thread_id=cleaned_thread_id,
            status="error",
            execution_status="failed",
            errors=[f"No checkpoint found for thread_id '{cleaned_thread_id}'."],
        )

    if not snapshot.next:
        return AgentExecutionResult(
            thread_id=cleaned_thread_id,
            status="error",
            original_request=snapshot.values.get("original_request"),
            request=snapshot.values.get("request"),
            execution_status=str(snapshot.values.get("execution_status", "planned")),
            errors=[f"Workflow thread '{cleaned_thread_id}' is not paused at an interrupt."],
        )

    try:
        raw_output = active_graph.invoke(Command(resume=cleaned_answers), config=config)
        return _build_result_from_output(cleaned_thread_id, raw_output)
    except Exception as exc:
        return AgentExecutionResult(
            thread_id=cleaned_thread_id,
            status="error",
            execution_status="failed",
            errors=[f"Workflow resume failed ({type(exc).__name__}): {exc}"],
        )


def get_workflow_state(
    thread_id: str,
    *,
    graph: CompiledStateGraph | None = None,
) -> AgentState | None:
    """Retrieve the checkpointed AgentState for a given thread_id, if present."""
    cleaned_thread_id = (thread_id or "").strip()
    if not cleaned_thread_id:
        return None
    active_graph = graph if graph is not None else get_default_graph()
    snapshot = active_graph.get_state({"configurable": {"thread_id": cleaned_thread_id}})
    if snapshot is None or not snapshot.values:
        return None
    return dict(snapshot.values)  # type: ignore[return-value]
