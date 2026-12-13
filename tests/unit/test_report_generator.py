"""Unit tests for 13-section Markdown and JSON market report generation."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app.config import Settings
from app.models.hiring_request import HiringRequestDraft
from app.models.job_posting import JobPosting, JobSearchSummary
from app.models.market_report import MarketReport, ReportNarrativePayload
from app.models.search_plan import SearchPlan
from app.services import report_generator
from app.services.market_analysis import analyze_market


def _sample_postings() -> list[JobPosting]:
    return [
        JobPosting(
            job_id="101",
            title="Senior Python Developer",
            company="CloudCorp",
            location="Bengaluru",
            description="Python, FastAPI, PostgreSQL, Docker, Hybrid.",
            redirect_url="https://www.adzuna.in/land/ad/101",
            salary_min=1800000,
            salary_max=2400000,
            salary_currency="INR",
            salary_is_predicted=False,
        ),
        JobPosting(
            job_id="102",
            title="Python Backend Engineer",
            company="DataWave",
            location="Bengaluru",
            description="Python, AWS, Kubernetes, Remote.",
            redirect_url="https://www.adzuna.in/land/ad/102",
        ),
    ]


def test_generate_market_report_markdown_json_and_consistency(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Deterministic fallback report must include all 13 sections and match analysis numbers."""
    monkeypatch.setenv("OPENAI_API_KEY", "")
    postings = _sample_postings()
    analysis = analyze_market(postings)
    draft = HiringRequestDraft(job_title="Python Developer", location="Bengaluru")
    plan = SearchPlan(
        primary_job_title="Python Developer",
        alternative_job_titles=["Python Engineer"],
        locations=["Bengaluru"],
        search_keywords=["Python", "Developer"],
        search_rationale="Target Bengaluru Python postings.",
    )
    summary = JobSearchSummary(
        postings=postings,
        raw_count=2,
        deduplicated_count=2,
        duplicates_removed=0,
        status="success",
    )

    report = report_generator.generate_market_report(
        request=draft,
        analysis=analysis,
        postings=postings,
        search_plan=plan,
        search_summary=summary,
        report_id="test-report-01",
        settings=Settings(_env_file=None),
        reports_dir=tmp_path,
        save_to_disk=True,
    )

    assert report.generation_mode == "deterministic_fallback"
    assert report.salary_disclosure_rate_pct == analysis.salary_analysis.salary_disclosure_rate_pct
    assert report.research_scope.sample_size == 2
    assert len(report.sources) == 2

    for section_idx in range(1, 14):
        assert f"## {section_idx}." in report.markdown_content

    assert report.markdown_path is not None
    assert report.json_path is not None
    md_file = Path(report.markdown_path)
    json_file = Path(report.json_path)
    assert md_file.exists()
    assert json_file.exists()

    parsed = MarketReport.model_validate(json.loads(json_file.read_text(encoding="utf-8")))
    assert parsed.report_id == "test-report-01"
    assert parsed.salary_disclosure_rate_pct == 50.0


def test_generate_report_handles_empty_data_without_inventing_metrics(tmp_path: Path) -> None:
    """Empty retrieval dataset must still produce a valid report flagging unavailable metrics."""
    analysis = analyze_market([])
    report = report_generator.generate_market_report(
        request=HiringRequestDraft(job_title="Python Developer", location="Bengaluru"),
        analysis=analysis,
        postings=[],
        reports_dir=tmp_path,
        settings=Settings(_env_file=None, OPENAI_API_KEY=""),
        save_to_disk=False,
    )

    assert report.research_scope.sample_size == 0
    assert report.salary_disclosure_rate_pct == 0.0
    assert any("All market metrics" in m for m in report.unsupported_or_unavailable_metrics)


def test_generate_report_with_mocked_openai_narrative(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Configured OpenAI should synthesize narrative sections via structured output."""
    postings = _sample_postings()
    analysis = analyze_market(postings)
    narrative = ReportNarrativePayload(
        executive_summary="Observed 2 postings in Bengaluru with 50.0% salary disclosure.",
        job_market_demand="Demand observed across CloudCorp and DataWave.",
        seniority_and_work_mode_insights="Sample includes 1 Hybrid and 1 Remote posting.",
        key_findings=["Python appeared in 100.0% of retrieved postings."],
    )
    mock_structured = MagicMock()
    mock_structured.invoke.return_value = narrative
    mock_chat = MagicMock()
    mock_chat.with_structured_output.return_value = mock_structured
    monkeypatch.setattr(report_generator, "ChatOpenAI", MagicMock(return_value=mock_chat))

    report = report_generator.generate_market_report(
        request=HiringRequestDraft(job_title="Python Developer", location="Bengaluru"),
        analysis=analysis,
        postings=postings,
        settings=Settings(_env_file=None, OPENAI_API_KEY="sk-test-narrative"),
        reports_dir=tmp_path,
        save_to_disk=False,
    )

    assert report.generation_mode == "openai"
    assert report.executive_summary == narrative.executive_summary


def test_report_filename_and_path_traversal_validation(tmp_path: Path) -> None:
    """Unsafe filenames and path traversal attempts must be rejected."""
    with pytest.raises(ValueError):
        report_generator.sanitize_report_identifier("---")

    with pytest.raises(ValueError):
        report_generator._resolve_safe_export_path(tmp_path, "../escape.md")
