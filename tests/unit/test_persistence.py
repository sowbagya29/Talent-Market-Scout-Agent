"""Unit tests for SQLite ResearchRepository persistence and corruption resilience."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from app.models.agent_result import AgentExecutionResult
from app.models.hiring_request import HiringRequestDraft
from app.models.job_posting import JobPosting
from app.models.search_plan import SearchPlan
from app.services.market_analysis import analyze_market
from app.services.persistence import ResearchRepository
from app.services.report_generator import generate_market_report


def test_repository_save_upsert_and_retrieve_without_duplicates(tmp_path: Path) -> None:
    """Resuming the same thread_id must update the existing SQLite row cleanly."""
    repo = ResearchRepository(db_path=tmp_path / "test_tms.db")
    req = HiringRequestDraft(job_title="Engineer", location="Texas")

    paused = AgentExecutionResult(
        thread_id="thread-abc",
        status="interrupted",
        original_request=req,
        request=req,
        execution_status="clarification_needed",
    )
    first_record = repo.save_or_update_run(paused)
    assert first_record.workflow_status == "interrupted"

    clarified_req = HiringRequestDraft(job_title="Python Backend Engineer", location="Austin, TX")
    postings = [
        JobPosting(
            job_id="777",
            title="Python Backend Engineer",
            company="AustinCloud",
            location="Austin, TX",
            description="Python and FastAPI.",
        )
    ]
    analysis = analyze_market(postings)
    report = generate_market_report(
        request=clarified_req,
        analysis=analysis,
        postings=postings,
        reports_dir=tmp_path / "reports",
        save_to_disk=False,
    )
    completed = AgentExecutionResult(
        thread_id="thread-abc",
        research_id=first_record.research_id,
        status="completed",
        original_request=req,
        request=clarified_req,
        search_plan=SearchPlan(
            primary_job_title="Python Backend Engineer",
            locations=["Austin, TX"],
            search_rationale="Targeted Austin search.",
        ),
        retrieved_jobs=postings,
        market_analysis=analysis,
        market_report=report,
        execution_status="jobs_retrieved",
        search_status="success",
        analysis_status="completed",
        report_status="completed",
    )
    updated_record = repo.save_or_update_run(completed)

    assert updated_record.research_id == first_record.research_id
    assert len(repo.list_runs()) == 1
    assert repo.get_run_by_thread("thread-abc") is not None
    assert len(repo.list_reports()) == 1

    assert repo.update_status(first_record.research_id, "archived") is True
    reloaded = repo.get_run(first_record.research_id)
    assert reloaded is not None
    assert reloaded.workflow_status == "archived"


def test_repository_handles_missing_and_corrupted_records(tmp_path: Path) -> None:
    """Missing IDs return None and corrupted JSON columns degrade safely without crashing."""
    db_file = tmp_path / "corrupt.db"
    repo = ResearchRepository(db_path=db_file)
    assert repo.get_run("does-not-exist") is None

    req = HiringRequestDraft(job_title="Python Developer", location="Bangalore")
    saved = repo.save_or_update_run(
        AgentExecutionResult(
            thread_id="thread-corrupt",
            status="completed",
            original_request=req,
            request=req,
        )
    )

    with sqlite3.connect(db_file) as conn:
        conn.execute(
            """
            UPDATE research_runs
            SET retrieved_jobs_json = '{bad-json', market_report_json = '{bad-report'
            WHERE research_id = ?
            """,
            (saved.research_id,),
        )
        conn.commit()

    loaded = repo.get_run(saved.research_id)
    assert loaded is not None
    assert loaded.is_corrupted is True
    assert loaded.retrieved_jobs == []
    assert loaded.market_report is None
    assert repo.list_reports() == []
    summaries = repo.list_runs()
    assert len(summaries) == 1
    assert summaries[0].is_corrupted is True
