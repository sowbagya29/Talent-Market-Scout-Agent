"""Integration tests for the compiled LangGraph workflow, interrupts, and checkpointing."""

from __future__ import annotations

import pytest
from langgraph.types import Command

from app.agent import (
    build_agent_graph,
    build_checkpointer,
    get_workflow_state,
    resume_research_workflow,
    start_research_workflow,
)
from app.models import HiringRequestDraft


@pytest.fixture(autouse=True)
def _disable_external_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure Task 2 workflow tests never invoke external OpenAI or Adzuna APIs."""
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("ADZUNA_APP_ID", "")
    monkeypatch.setenv("ADZUNA_APP_KEY", "")


def test_graph_compiles_with_in_memory_checkpointer() -> None:
    """Graph must compile cleanly with InMemorySaver without API keys."""
    checkpointer = build_checkpointer()
    graph = build_agent_graph(checkpointer=checkpointer)
    assert graph is not None
    assert graph.checkpointer is checkpointer


@pytest.mark.parametrize(
    ("job_title", "location"),
    [
        ("Python Developer", "Bangalore"),
        ("Senior Java Backend Developer", "Hyderabad"),
    ],
)
def test_clear_request_reaches_search_plan_without_interrupt(
    job_title: str,
    location: str,
) -> None:
    """Clear hiring requests should skip clarification and produce a SearchPlan."""
    graph = build_agent_graph()
    result = start_research_workflow(
        HiringRequestDraft(job_title=job_title, location=location, seniority="Senior"),
        thread_id=f"clear-{job_title[:6]}",
        graph=graph,
    )

    assert result.status == "completed"
    assert result.execution_status == "planned"
    assert result.llm_mode == "deterministic_fallback"
    assert result.clarification_round == 0
    assert result.interrupt_payload is None
    assert result.search_plan is not None
    assert result.search_plan.primary_job_title == job_title
    assert location in result.search_plan.locations
    assert len(result.search_plan.search_keywords) >= 2
    assert result.errors == []


def test_ambiguous_request_interrupts_resumes_reassesses_and_plans() -> None:
    """Ambiguous request must interrupt, persist checkpoint, resume by thread_id, and plan."""
    graph = build_agent_graph()
    thread_id = "ambiguous-e2e-1"

    initial = start_research_workflow(
        {"job_title": "Engineer", "location": "Texas"},
        thread_id=thread_id,
        graph=graph,
    )

    assert initial.status == "interrupted"
    assert initial.interrupt_payload is not None
    assert initial.interrupt_payload.original_request.job_title == "Engineer"
    assert initial.interrupt_payload.original_request.location == "Texas"
    assert 1 <= len(initial.interrupt_payload.questions) <= 3
    field_names = {q.field_name for q in initial.interrupt_payload.questions}
    assert "job_title" in field_names
    assert "location" in field_names

    paused_state = get_workflow_state(thread_id, graph=graph)
    assert paused_state is not None
    assert paused_state["execution_status"] == "clarification_needed"

    resumed = resume_research_workflow(
        thread_id,
        {
            "job_title": "Python Backend Developer",
            "location": "Austin, TX",
            "work_mode": "Hybrid",
        },
        graph=graph,
    )

    assert resumed.status == "completed"
    assert resumed.execution_status == "planned"
    assert resumed.clarification_round == 1
    assert resumed.user_answers == {
        "job_title": "Python Backend Developer",
        "location": "Austin, TX",
        "work_mode": "Hybrid",
    }
    assert resumed.original_request is not None
    assert resumed.original_request.job_title == "Engineer"
    assert resumed.request is not None
    assert resumed.request.job_title == "Python Backend Developer"
    assert resumed.request.location == "Austin, TX"
    assert resumed.request.work_mode == "Hybrid"
    assert resumed.search_plan is not None
    assert resumed.search_plan.primary_job_title == "Python Backend Developer"
    assert "Austin, TX" in resumed.search_plan.locations
    assert "Austin" in resumed.search_plan.locations

    final_state = get_workflow_state(thread_id, graph=graph)
    assert final_state is not None
    assert final_state["execution_status"] == "planned"
    assert final_state["user_answers"]["job_title"] == "Python Backend Developer"


def test_data_professional_ambiguous_request_flow() -> None:
    """Umbrella role 'Data Professional, Bangalore' should trigger clarification then plan."""
    graph = build_agent_graph()
    first = start_research_workflow(
        {"job_title": "Data Professional", "location": "Bangalore"},
        thread_id="data-prof-1",
        graph=graph,
    )

    assert first.status == "interrupted"
    assert first.interrupt_payload is not None
    assert first.interrupt_payload.questions[0].field_name == "job_title"
    assert first.interrupt_payload.questions[0].answer_type == "choice"

    second = resume_research_workflow(
        "data-prof-1",
        {"job_title": "Data Engineer"},
        graph=graph,
    )

    assert second.status == "completed"
    assert second.search_plan is not None
    assert second.search_plan.primary_job_title == "Data Engineer"
    assert "Analytics Engineer" in second.search_plan.alternative_job_titles


def test_max_clarification_rounds_prevents_infinite_loops() -> None:
    """Repeated ambiguous answers must stop after max_clarification_rounds with warnings."""
    graph = build_agent_graph()
    thread_id = "max-rounds-1"

    step1 = start_research_workflow(
        {"job_title": "Developer", "location": "India"},
        thread_id=thread_id,
        max_clarification_rounds=2,
        graph=graph,
    )
    assert step1.status == "interrupted"

    # Round 1 still vague
    step2 = resume_research_workflow(
        thread_id,
        {"job_title": "Developer", "location": "India"},
        graph=graph,
    )
    assert step2.status == "interrupted"
    assert step2.interrupt_payload is not None
    assert step2.interrupt_payload.round_number == 2

    # Round 2 still vague -> must hit cap and proceed to SearchPlan with explicit warning
    step3 = resume_research_workflow(
        thread_id,
        {"job_title": "Developer", "location": "India"},
        graph=graph,
    )
    assert step3.status == "completed"
    assert step3.execution_status == "planned"
    assert step3.clarification_round == 2
    assert step3.search_plan is not None
    assert any("Maximum clarification rounds" in w for w in step3.warnings)


def test_invalid_resume_payloads_and_missing_thread_handled_cleanly() -> None:
    """Invalid resume payloads and unknown thread IDs must fail safely without corrupting state."""
    graph = build_agent_graph()
    thread_id = "invalid-resume-1"

    missing = resume_research_workflow(
        "nonexistent-thread", {"job_title": "Python Dev"}, graph=graph
    )
    assert missing.status == "error"
    assert any("No checkpoint found" in err for err in missing.errors)

    started = start_research_workflow(
        {"job_title": "Engineer", "location": "Texas"},
        thread_id=thread_id,
        graph=graph,
    )
    assert started.status == "interrupted"

    # Empty dict rejected before corrupting checkpoint
    bad1 = resume_research_workflow(thread_id, {}, graph=graph)
    assert bad1.status == "error"
    assert any("Invalid resume payload" in err for err in bad1.errors)

    # Non-dict rejected before corrupting checkpoint
    bad2 = resume_research_workflow(thread_id, "not-a-dict", graph=graph)
    assert bad2.status == "error"
    assert any("Invalid resume payload" in err for err in bad2.errors)

    # Same thread can still be cleanly resumed afterward with valid data
    recovered = resume_research_workflow(
        thread_id,
        {"job_title": "DevOps Engineer", "location": "Dallas, TX"},
        graph=graph,
    )
    assert recovered.status == "completed"
    assert recovered.search_plan is not None
    assert recovered.search_plan.primary_job_title == "DevOps Engineer"


def test_direct_graph_invalid_command_resume_exits_safely() -> None:
    """Direct Command(resume=...) with invalid data inside clarify_request exits with error."""
    graph = build_agent_graph()
    config = {"configurable": {"thread_id": "direct-bad-resume"}}
    initial = graph.invoke(
        {"original_request": HiringRequestDraft(job_title="Engineer", location="Texas")},
        config=config,
    )
    assert "__interrupt__" in initial

    resumed = graph.invoke(Command(resume="invalid-string-payload"), config=config)
    assert resumed["execution_status"] == "failed"
    assert any("Invalid resume payload" in err for err in resumed["errors"])
