"""Streamlit application entrypoint for Talent Market Scout."""

from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import streamlit as st  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.ui.components import inject_design_system  # noqa: E402
from app.ui.pages import (  # noqa: E402
    init_session_state,
    render_dashboard,
    render_market_intelligence,
    render_new_market_research,
    render_reports,
    render_research_history,
    render_settings,
    render_sidebar,
)


def run_app() -> None:
    """Configure and render the Talent Market Scout Streamlit application."""
    st.set_page_config(
        page_title="Talent Market Scout",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    inject_design_system()
    init_session_state()

    settings = get_settings()
    current_page = str(st.session_state["active_page"])
    active_page = render_sidebar(current_page, settings)

    if active_page == "Dashboard":
        render_dashboard(settings)
    elif active_page == "New Market Research":
        render_new_market_research(settings)
    elif active_page == "Research History":
        render_research_history()
    elif active_page == "Market Intelligence":
        render_market_intelligence(settings)
    elif active_page == "Reports":
        render_reports(settings)
    elif active_page == "Settings":
        render_settings(settings)


if __name__ == "__main__":
    run_app()
