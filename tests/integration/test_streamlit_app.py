"""Integration tests for the integrated Talent Market Scout Streamlit application."""

from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP_ENTRYPOINT = str(Path(__file__).resolve().parents[2] / "app" / "main.py")


@pytest.fixture(autouse=True)
def _isolated_storage_and_no_keys(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Isolate SQLite DB, report directory, and disable live API keys for UI tests."""
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("ADZUNA_APP_ID", "")
    monkeypatch.setenv("ADZUNA_APP_KEY", "")
    monkeypatch.setenv("TMS_DB_PATH", str(tmp_path / "ui_test.db"))
    monkeypatch.setenv("TMS_REPORTS_DIR", str(tmp_path / "reports"))


def test_dashboard_and_empty_states_render_without_credentials() -> None:
    """Dashboard, sidebar, Research History, Market Intelligence, and Reports render safely."""
    at = AppTest.from_file(APP_ENTRYPOINT)
    at.run(timeout=20)

    assert not at.exception
    sidebar_buttons = [btn.label for btn in at.sidebar.button]
    assert sidebar_buttons == [
        "Dashboard",
        "New Market Research",
        "Research History",
        "Market Intelligence",
        "Reports",
        "Settings",
    ]
    assert "New Market Research" in [btn.label for btn in at.main.button]

    for page_label in ("Research History", "Market Intelligence", "Reports"):
        nav_btn = next(btn for btn in at.sidebar.button if btn.label == page_label)
        nav_btn.click()
        at.run(timeout=20)
        assert not at.exception


def test_clear_hiring_request_submission_executes_workflow_and_displays_report() -> None:
    """Submitting a clear request runs LangGraph, persists to SQLite, and populates Reports."""
    at = AppTest.from_file(APP_ENTRYPOINT)
    at.run(timeout=20)

    cta_button = next(btn for btn in at.main.button if btn.key == "dashboard_new_research_cta")
    cta_button.click()
    at.run(timeout=20)

    assert not at.exception
    assert len(at.text_input) == 2
    assert len(at.selectbox) == 3

    at.text_input(key="form_job_title").input("Senior Backend Engineer")
    at.text_input(key="form_location").input("Bengaluru, India")
    at.selectbox(key="form_seniority").select("Senior")
    at.selectbox(key="form_work_mode").select("Hybrid")
    at.selectbox(key="form_currency").select("INR")
    at.text_area(key="form_additional_requirements").input("Python and PostgreSQL.")

    submit_button = next(btn for btn in at.button if "Start Market Research" in btn.label)
    submit_button.click()
    at.run(timeout=20)

    assert not at.exception
    active_result = at.session_state["active_result"]
    assert active_result is not None
    assert active_result.status == "completed"
    assert active_result.search_plan is not None
    assert active_result.market_report is not None

    # Navigate to Reports and verify generated report renders
    reports_nav = next(btn for btn in at.sidebar.button if btn.label == "Reports")
    reports_nav.click()
    at.run(timeout=20)

    assert not at.exception
    rendered_md = " ".join(md.value for md in at.markdown)
    assert "Senior Backend Engineer" in rendered_md
    assert "1. Executive Summary" in rendered_md


def test_ambiguous_request_clarification_ui_resumes_same_thread() -> None:
    """Ambiguous request renders Clarification Interface and resumes with same thread_id."""
    at = AppTest.from_file(APP_ENTRYPOINT)
    at.run(timeout=20)

    nav_new = next(btn for btn in at.sidebar.button if btn.label == "New Market Research")
    nav_new.click()
    at.run(timeout=20)

    at.text_input(key="form_job_title").input("Engineer")
    at.text_input(key="form_location").input("Texas")
    submit_btn = next(btn for btn in at.button if "Start Market Research" in btn.label)
    submit_btn.click()
    at.run(timeout=20)

    assert not at.exception
    paused_result = at.session_state["active_result"]
    assert paused_result is not None
    assert paused_result.status == "interrupted"
    paused_thread_id = paused_result.thread_id
    assert paused_result.interrupt_payload is not None

    # Fill clarification text inputs generated dynamically
    clarify_inputs = [ti for ti in at.text_input if ti.key and ti.key.startswith("clarify_")]
    assert len(clarify_inputs) == 2
    clarify_inputs[0].input("Python Backend Engineer")
    clarify_inputs[1].input("Austin, TX")

    resume_btn = next(btn for btn in at.button if "Submit Clarifications & Resume" in btn.label)
    resume_btn.click()
    at.run(timeout=20)

    assert not at.exception
    resumed_result = at.session_state["active_result"]
    assert resumed_result is not None
    assert resumed_result.thread_id == paused_thread_id
    assert resumed_result.status == "completed"
    assert resumed_result.search_plan is not None
    assert resumed_result.search_plan.primary_job_title == "Python Backend Engineer"


def test_settings_page_renders_without_exposing_secrets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Settings page should render diagnostics without printing secret credential values."""
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret-value-must-not-leak")
    monkeypatch.setenv("ADZUNA_APP_ID", "demo-app-id")
    monkeypatch.setenv("ADZUNA_APP_KEY", "adzuna-secret-value-must-not-leak")

    at = AppTest.from_file(APP_ENTRYPOINT)
    at.run(timeout=20)

    settings_nav = next(btn for btn in at.sidebar.button if btn.label == "Settings")
    settings_nav.click()
    at.run(timeout=20)

    assert not at.exception
    rendered_html = " ".join(md.value for md in at.markdown)
    assert "sk-secret-value-must-not-leak" not in rendered_html
    assert "adzuna-secret-value-must-not-leak" not in rendered_html
    assert "OPENAI_API_KEY" in rendered_html
    assert "ADZUNA_COUNTRY" in rendered_html
