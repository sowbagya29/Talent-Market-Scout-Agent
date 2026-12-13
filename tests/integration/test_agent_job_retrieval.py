"""Integration tests for Adzuna job retrieval within the LangGraph agent workflow."""

from __future__ import annotations

import httpx
import pytest

from app.agent import (
    build_agent_graph,
    get_workflow_state,
    resume_research_workflow,
    start_research_workflow,
)
from app.models import HiringRequestDraft, JobPosting, JobSearchSummary, SearchQueryMetadata


@pytest.fixture(autouse=True)
def _clear_openai_for_deterministic_planning(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep OpenAI deterministic during agent job-retrieval integration tests."""
    monkeypatch.setenv("OPENAI_API_KEY", "")


def test_agent_skips_job_retrieval_without_adzuna_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When Adzuna credentials are missing, retrieve_jobs skips without calling HTTPX."""
    monkeypatch.setenv("ADZUNA_APP_ID", "")
    monkeypatch.setenv("ADZUNA_APP_KEY", "")

    def fail_if_called(*args: object, **kwargs: object) -> object:
        raise AssertionError("search_jobs_for_plan must not run without Adzuna credentials")

    monkeypatch.setattr("app.agent.nodes.search_jobs_for_plan", fail_if_called)

    graph = build_agent_graph()
    result = start_research_workflow(
        HiringRequestDraft(job_title="Python Developer", location="Bangalore"),
        thread_id="no-adzuna-creds",
        graph=graph,
    )

    assert result.status == "completed"
    assert result.search_status == "skipped"
    assert result.retrieved_jobs == []
    assert result.search_plan is not None


def test_agent_clarification_then_job_retrieval_saves_results_in_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ambiguous request interrupts, resumes, plans, and stores deduplicated Adzuna jobs."""
    monkeypatch.setenv("ADZUNA_APP_ID", "mock-app-id")
    monkeypatch.setenv("ADZUNA_APP_KEY", "mock-app-key")
    monkeypatch.setenv("ADZUNA_COUNTRY", "in")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "count": 2,
                "results": [
                    {
                        "id": "8801",
                        "title": "Python Backend Developer",
                        "company": {"display_name": "CloudWorks"},
                        "location": {"display_name": "Bengaluru"},
                        "redirect_url": "https://www.adzuna.in/land/ad/8801",
                        "salary_min": 1400000,
                        "salary_max": 2000000,
                    },
                    {
                        "id": "8802",
                        "title": "Python Engineer",
                        "company": {"display_name": "DataForge"},
                        "location": {"display_name": "Bengaluru"},
                        "redirect_url": "https://www.adzuna.in/land/ad/8802",
                    },
                ],
            },
        )

    transport = httpx.MockTransport(handler)
    original_client_init = httpx.Client.__init__

    def patched_client_init(self: httpx.Client, *args: object, **kwargs: object) -> None:
        kwargs.setdefault("transport", transport)
        original_client_init(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(httpx.Client, "__init__", patched_client_init)

    graph = build_agent_graph()
    thread_id = "hitl-adzuna-1"
    paused = start_research_workflow(
        {"job_title": "Developer", "location": "India"},
        thread_id=thread_id,
        graph=graph,
    )
    assert paused.status == "interrupted"

    completed = resume_research_workflow(
        thread_id,
        {"job_title": "Python Backend Developer", "location": "Bengaluru"},
        graph=graph,
    )

    assert completed.status == "completed"
    assert completed.execution_status == "jobs_retrieved"
    assert completed.search_status == "success"
    assert completed.search_plan is not None
    assert len(completed.retrieved_jobs) == 2
    assert {job.job_id for job in completed.retrieved_jobs} == {"8801", "8802"}
    assert completed.search_metadata is not None
    assert completed.search_metadata.deduplicated_count == 2

    checkpointed = get_workflow_state(thread_id, graph=graph)
    assert checkpointed is not None
    assert checkpointed["search_status"] == "success"
    assert len(checkpointed["retrieved_jobs"]) == 2


def test_agent_records_search_failures_safely(monkeypatch: pytest.MonkeyPatch) -> None:
    """Total Adzuna retrieval failures must be recorded safely in AgentState."""
    monkeypatch.setenv("ADZUNA_APP_ID", "mock-app-id")
    monkeypatch.setenv("ADZUNA_APP_KEY", "mock-app-key")

    failed_summary = JobSearchSummary(
        postings=[],
        raw_count=0,
        deduplicated_count=0,
        duplicates_removed=0,
        queries_executed=[
            SearchQueryMetadata(
                query="Python Developer",
                location="Bengaluru",
                country="in",
                pages_requested=1,
                pages_fetched=0,
                results_received=0,
                status="failed",
                error="Adzuna API returned HTTP 500.",
            )
        ],
        status="failed",
        errors=["Adzuna API returned HTTP 500."],
    )
    monkeypatch.setattr(
        "app.agent.nodes.search_jobs_for_plan", lambda plan, settings: failed_summary
    )

    graph = build_agent_graph()
    result = start_research_workflow(
        HiringRequestDraft(job_title="Python Developer", location="Bengaluru"),
        thread_id="adzuna-fail-1",
        graph=graph,
    )

    assert result.status == "error"
    assert result.execution_status == "failed"
    assert result.search_status == "failed"
    assert result.search_errors == ["Adzuna API returned HTTP 500."]
    assert result.search_plan is not None
    assert isinstance(result.retrieved_jobs, list)
    assert all(isinstance(j, JobPosting) for j in result.retrieved_jobs)
