"""Lightweight SQLite persistence for Talent Market Scout research runs and reports."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import TypeVar
from uuid import uuid4

from pydantic import BaseModel, TypeAdapter, ValidationError

from app.models.agent_result import AgentExecutionResult
from app.models.hiring_request import HiringRequestDraft
from app.models.job_posting import JobPosting
from app.models.market_analysis import MarketAnalysisResult
from app.models.market_report import MarketReport
from app.models.research_record import ResearchRecord, ResearchRecordSummary
from app.models.search_plan import SearchPlan

DEFAULT_DB_PATH = Path("data/talent_market_scout.db")


def get_default_db_path() -> Path:
    """Resolve the SQLite database path, allowing safe environment override for tests."""
    override = os.getenv("TMS_DB_PATH", "").strip()
    return Path(override) if override else DEFAULT_DB_PATH


_ModelT = TypeVar("_ModelT", bound=BaseModel)
_JOBS_ADAPTER = TypeAdapter(list[JobPosting])
_STR_LIST_ADAPTER = TypeAdapter(list[str])

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS research_runs (
    research_id TEXT PRIMARY KEY,
    thread_id TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    workflow_status TEXT NOT NULL,
    execution_status TEXT NOT NULL,
    search_status TEXT NOT NULL,
    analysis_status TEXT NOT NULL,
    report_status TEXT NOT NULL,
    job_title TEXT NOT NULL,
    location TEXT NOT NULL,
    original_request_json TEXT NOT NULL,
    current_request_json TEXT,
    search_plan_json TEXT,
    retrieved_jobs_json TEXT NOT NULL,
    market_analysis_json TEXT,
    market_report_json TEXT,
    warnings_json TEXT NOT NULL,
    errors_json TEXT NOT NULL
);
"""


def _safe_parse_model(raw: str | None, model_cls: type[_ModelT]) -> tuple[_ModelT | None, bool]:
    """Parse optional JSON into a Pydantic model, returning (None, True) if corrupted."""
    if not raw:
        return None, False
    try:
        return model_cls.model_validate_json(raw), False
    except (ValidationError, ValueError):
        return None, True


def _safe_parse_jobs(raw: str | None) -> tuple[list[JobPosting], bool]:
    if not raw:
        return [], False
    try:
        return _JOBS_ADAPTER.validate_json(raw), False
    except (ValidationError, ValueError):
        return [], True


def _safe_parse_str_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        return _STR_LIST_ADAPTER.validate_json(raw)
    except (ValidationError, ValueError):
        return []


def _parse_iso_datetime(raw: str | None) -> datetime:
    if not raw:
        return datetime.now(UTC)
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        return datetime.now(UTC)


class ResearchRepository:
    """SQLite-backed persistence repository for research runs and generated reports."""

    def __init__(self, db_path: Path | None = None) -> None:
        self._db_path = db_path if db_path is not None else get_default_db_path()
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @property
    def db_path(self) -> Path:
        """Return the resolved SQLite database file path."""
        return self._db_path

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(_SCHEMA_SQL)
            conn.commit()

    def save_or_update_run(
        self,
        result: AgentExecutionResult,
        *,
        research_id: str | None = None,
    ) -> ResearchRecord:
        """Insert or update a research run keyed uniquely by thread_id (no duplicate runs)."""
        original_req = result.original_request or result.request
        if original_req is None:
            raise ValueError("Cannot persist a research run without an original_request.")

        current_req = result.request or original_req
        now_iso = datetime.now(UTC).isoformat()

        with self._connect() as conn:
            existing = conn.execute(
                "SELECT research_id, created_at FROM research_runs WHERE thread_id = ?",
                (result.thread_id,),
            ).fetchone()

            resolved_id = (
                str(existing["research_id"])
                if existing is not None
                else (research_id or result.research_id or f"res-{uuid4().hex[:10]}")
            )
            created_iso = str(existing["created_at"]) if existing is not None else now_iso

            conn.execute(
                """
                INSERT INTO research_runs (
                    research_id, thread_id, created_at, updated_at,
                    workflow_status, execution_status, search_status,
                    analysis_status, report_status,
                    job_title, location,
                    original_request_json, current_request_json,
                    search_plan_json, retrieved_jobs_json,
                    market_analysis_json, market_report_json,
                    warnings_json, errors_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(thread_id) DO UPDATE SET
                    updated_at = excluded.updated_at,
                    workflow_status = excluded.workflow_status,
                    execution_status = excluded.execution_status,
                    search_status = excluded.search_status,
                    analysis_status = excluded.analysis_status,
                    report_status = excluded.report_status,
                    job_title = excluded.job_title,
                    location = excluded.location,
                    current_request_json = excluded.current_request_json,
                    search_plan_json = excluded.search_plan_json,
                    retrieved_jobs_json = excluded.retrieved_jobs_json,
                    market_analysis_json = excluded.market_analysis_json,
                    market_report_json = excluded.market_report_json,
                    warnings_json = excluded.warnings_json,
                    errors_json = excluded.errors_json
                """,
                (
                    resolved_id,
                    result.thread_id,
                    created_iso,
                    now_iso,
                    result.status,
                    result.execution_status,
                    result.search_status,
                    result.analysis_status,
                    result.report_status,
                    current_req.job_title,
                    current_req.location,
                    original_req.model_dump_json(),
                    current_req.model_dump_json(),
                    result.search_plan.model_dump_json() if result.search_plan else None,
                    _JOBS_ADAPTER.dump_json(result.retrieved_jobs).decode("utf-8"),
                    result.market_analysis.model_dump_json() if result.market_analysis else None,
                    result.market_report.model_dump_json() if result.market_report else None,
                    json.dumps(result.warnings),
                    json.dumps(result.errors),
                ),
            )
            conn.commit()

        loaded = self.get_run(resolved_id)
        assert loaded is not None
        return loaded

    def _row_to_record(self, row: sqlite3.Row) -> ResearchRecord | None:
        original_req, orig_bad = _safe_parse_model(row["original_request_json"], HiringRequestDraft)
        if orig_bad or original_req is None:
            return None

        current_req, curr_bad = _safe_parse_model(row["current_request_json"], HiringRequestDraft)
        search_plan, plan_bad = _safe_parse_model(row["search_plan_json"], SearchPlan)
        jobs, jobs_bad = _safe_parse_jobs(row["retrieved_jobs_json"])
        analysis, analysis_bad = _safe_parse_model(
            row["market_analysis_json"], MarketAnalysisResult
        )
        report, report_bad = _safe_parse_model(row["market_report_json"], MarketReport)

        corrupted = any((curr_bad, plan_bad, jobs_bad, analysis_bad, report_bad))
        warnings = _safe_parse_str_list(row["warnings_json"])
        if corrupted:
            warnings.append("One or more stored JSON sections were corrupted and safely skipped.")

        return ResearchRecord(
            research_id=str(row["research_id"]),
            thread_id=str(row["thread_id"]),
            created_at=_parse_iso_datetime(row["created_at"]),
            updated_at=_parse_iso_datetime(row["updated_at"]),
            workflow_status=str(row["workflow_status"]),
            execution_status=str(row["execution_status"]),
            search_status=str(row["search_status"]),
            analysis_status=str(row["analysis_status"]),
            report_status=str(row["report_status"]),
            original_request=original_req,
            request=current_req,
            search_plan=search_plan,
            retrieved_jobs=jobs,
            market_analysis=analysis,
            market_report=report,
            warnings=warnings,
            errors=_safe_parse_str_list(row["errors_json"]),
            is_corrupted=corrupted,
        )

    def get_run(self, research_id: str) -> ResearchRecord | None:
        """Load a complete ResearchRecord by research_id, returning None if missing/corrupted."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM research_runs WHERE research_id = ?",
                (research_id,),
            ).fetchone()
        if row is None:
            return None
        return self._row_to_record(row)

    def get_run_by_thread(self, thread_id: str) -> ResearchRecord | None:
        """Load a complete ResearchRecord by thread_id."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM research_runs WHERE thread_id = ?",
                (thread_id,),
            ).fetchone()
        if row is None:
            return None
        return self._row_to_record(row)

    def update_status(self, research_id: str, workflow_status: str) -> bool:
        """Update the workflow_status and updated_at timestamp for an existing record."""
        now_iso = datetime.now(UTC).isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE research_runs
                SET workflow_status = ?, updated_at = ?
                WHERE research_id = ?
                """,
                (workflow_status, now_iso, research_id),
            )
            conn.commit()
            return cur.rowcount > 0

    def list_runs(self, limit: int = 50) -> list[ResearchRecordSummary]:
        """List stored research runs newest first, tolerating corrupted payload rows."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM research_runs ORDER BY updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()

        summaries: list[ResearchRecordSummary] = []
        for row in rows:
            jobs, jobs_bad = _safe_parse_jobs(row["retrieved_jobs_json"])
            report, report_bad = _safe_parse_model(row["market_report_json"], MarketReport)
            summaries.append(
                ResearchRecordSummary(
                    research_id=str(row["research_id"]),
                    thread_id=str(row["thread_id"]),
                    job_title=str(row["job_title"]),
                    location=str(row["location"]),
                    workflow_status=str(row["workflow_status"]),
                    execution_status=str(row["execution_status"]),
                    search_status=str(row["search_status"]),
                    analysis_status=str(row["analysis_status"]),
                    report_status=str(row["report_status"]),
                    jobs_count=len(jobs),
                    has_report=report is not None,
                    is_corrupted=jobs_bad or report_bad,
                    created_at=_parse_iso_datetime(row["created_at"]),
                    updated_at=_parse_iso_datetime(row["updated_at"]),
                )
            )
        return summaries

    def list_reports(self, limit: int = 50) -> list[MarketReport]:
        """Return valid persisted MarketReport objects ordered newest first."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT market_report_json
                FROM research_runs
                WHERE market_report_json IS NOT NULL
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        reports: list[MarketReport] = []
        for row in rows:
            report, corrupted = _safe_parse_model(row["market_report_json"], MarketReport)
            if not corrupted and report is not None:
                reports.append(report)
        return reports
