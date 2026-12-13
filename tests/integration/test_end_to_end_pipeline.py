"""End-to-end integration tests for the full LangGraph pipeline and persistence."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from app.agent import build_agent_graph, resume_research_workflow, start_research_workflow
from app.models import HiringRequestDraft
from app.services import ResearchRepository


@pytest.fixture(autouse=True)
def _offline_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Keep tests offline and isolate report exports into tmp_path."""
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("TMS_REPORTS_DIR", str(tmp_path / "reports"))


def test_full_end_to_end_pipeline_with_mocked_adzuna_and_persistence(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Ambiguous request interrupts, resumes, retrieves jobs, analyzes, reports, and persists."""
    monkeypatch.setenv("ADZUNA_APP_ID", "mock-e2e-id")
    monkeypatch.setenv("ADZUNA_APP_KEY", "mock-e2e-key")
    monkeypatch.setenv("ADZUNA_COUNTRY", "in")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "count": 2,
                "results": [
                    {
                        "id": "e2e-1",
                        "title": "Senior Python Developer",
                        "company": {"display_name": "FinStack India"},
                        "location": {"display_name": "Bengaluru, Karnataka"},
                        "description": (
                            "Build Python, FastAPI, PostgreSQL, and AWS services. Hybrid."
                        ),
                        "redirect_url": "https://www.adzuna.in/land/ad/e2e-1",
                        "created": "2026-12-05T09:00:00Z",
                        "salary_min": 2000000,
                        "salary_max": 2800000,
                        "salary_currency": "INR",
                        "salary_is_predicted": 0,
                    },
                    {
                        "id": "e2e-2",
                        "title": "Python Software Engineer",
                        "company": {"display_name": "CloudGrid"},
                        "location": {"display_name": "Bengaluru, Karnataka"},
                        "description": "Python, Docker, Kubernetes, Remote.",
                        "redirect_url": "https://www.adzuna.in/land/ad/e2e-2",
                    },
                ],
            },
        )

    transport = httpx.MockTransport(handler)
    original_init = httpx.Client.__init__

    def patched_init(self: httpx.Client, *args: object, **kwargs: object) -> None:
        kwargs.setdefault("transport", transport)
        original_init(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(httpx.Client, "__init__", patched_init)

    graph = build_agent_graph()
    repo = ResearchRepository(db_path=tmp_path / "e2e.db")
    thread_id = "e2e-full-001"

    paused = start_research_workflow(
        {"job_title": "Developer", "location": "India"},
        thread_id=thread_id,
        graph=graph,
    )
    assert paused.status == "interrupted"
    repo.save_or_update_run(paused)

    completed = resume_research_workflow(
        thread_id,
        {"job_title": "Python Developer", "location": "Bengaluru"},
        graph=graph,
    )
    assert completed.status == "completed"
    assert completed.search_status == "success"
    assert completed.analysis_status == "completed"
    assert completed.report_status == "completed"
    assert completed.market_analysis is not None
    assert completed.market_analysis.sample_size == 2
    assert completed.market_analysis.salary_analysis.confirmed_salary_postings == 1
    assert completed.market_report is not None
    assert completed.market_report.markdown_path is not None
    assert Path(completed.market_report.markdown_path).exists()
    assert completed.market_report.json_path is not None
    assert Path(completed.market_report.json_path).exists()

    saved = repo.save_or_update_run(completed)
    assert len(repo.list_runs()) == 1
    assert saved.market_report is not None
    assert saved.market_report.research_scope.sample_size == 2


def test_downstream_analysis_and_report_failures_preserve_upstream_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If analysis or report generation fails, upstream SearchPlan and jobs stay intact."""
    monkeypatch.setenv("ADZUNA_APP_ID", "")
    monkeypatch.setenv("ADZUNA_APP_KEY", "")

    def broken_analysis(*args: object, **kwargs: object) -> object:
        raise RuntimeError("Simulated analysis error")

    monkeypatch.setattr("app.agent.nodes.analyze_market", broken_analysis)

    graph = build_agent_graph()
    res1 = start_research_workflow(
        HiringRequestDraft(job_title="Python Developer", location="Bengaluru"),
        thread_id="fail-analysis-1",
        graph=graph,
    )
    assert res1.search_plan is not None
    assert res1.analysis_status == "failed"
    assert res1.report_status == "not_started"
    assert any("Simulated analysis error" in err for err in res1.errors)

    # Now restore analysis and break report generator only
    monkeypatch.undo()
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("ADZUNA_APP_ID", "")
    monkeypatch.setenv("ADZUNA_APP_KEY", "")

    def broken_report(*args: object, **kwargs: object) -> object:
        raise RuntimeError("Simulated report error")

    monkeypatch.setattr("app.agent.nodes.generate_market_report", broken_report)

    res2 = start_research_workflow(
        HiringRequestDraft(job_title="Python Developer", location="Bengaluru"),
        thread_id="fail-report-1",
        graph=graph,
    )
    assert res2.search_plan is not None
    assert res2.analysis_status == "completed"
    assert res2.market_analysis is not None
    assert res2.report_status == "failed"
    assert any("Simulated report error" in err for err in res2.errors)
