"""Page renderers and sidebar navigation for the Talent Market Scout application."""

from __future__ import annotations

import html
import os
from typing import Final

import pandas as pd
import streamlit as st
from pydantic import ValidationError

from app.agent.runner import resume_research_workflow, start_research_workflow
from app.config import Settings
from app.models.agent_result import AgentExecutionResult
from app.models.hiring_request import HiringRequestDraft
from app.models.market_analysis import FrequencyEntry, MarketAnalysisResult, SkillDemandItem
from app.models.market_report import MarketReport
from app.models.research_record import ResearchRecord, ResearchRecordSummary
from app.models.search_plan import SearchPlan
from app.services.persistence import ResearchRepository, get_default_db_path
from app.ui.components import (
    TOKENS,
    MetricCardData,
    StatusTone,
    lucide_icon,
    render_banner,
    render_data_table,
    render_empty_state,
    render_metric_grid,
    render_page_header,
    render_section_title,
    status_badge,
)

NAV_ITEMS: Final[tuple[str, ...]] = (
    "Dashboard",
    "New Market Research",
    "Research History",
    "Market Intelligence",
    "Reports",
    "Settings",
)

SENIORITY_OPTIONS: Final[tuple[str, ...]] = (
    "Unspecified",
    "Junior / Entry",
    "Mid-Level",
    "Senior",
    "Staff / Principal",
    "Lead / Manager",
    "Director+",
)

WORK_MODE_OPTIONS: Final[tuple[str, ...]] = (
    "Unspecified",
    "On-site",
    "Hybrid",
    "Remote",
)

CURRENCY_OPTIONS: Final[tuple[str, ...]] = (
    "Unspecified",
    "INR",
    "USD",
    "EUR",
    "GBP",
    "SGD",
    "AUD",
)


def _get_repository() -> ResearchRepository:
    """Instantiate the SQLite research repository for the current environment."""
    return ResearchRepository()


def init_session_state() -> None:
    """Initialize required Streamlit session state keys safely."""
    if "active_page" not in st.session_state or st.session_state["active_page"] not in NAV_ITEMS:
        st.session_state["active_page"] = "Dashboard"
    if "draft_requests" not in st.session_state:
        st.session_state["draft_requests"] = []
    if "last_draft" not in st.session_state:
        st.session_state["last_draft"] = None
    if "active_result" not in st.session_state:
        st.session_state["active_result"] = None
    if "selected_research_id" not in st.session_state:
        st.session_state["selected_research_id"] = None


def navigate_to(page_name: str, *, research_id: str | None = None) -> None:
    """Navigate to a valid application page and optionally select a research record."""
    if research_id is not None:
        st.session_state["selected_research_id"] = research_id
    if page_name in NAV_ITEMS:
        st.session_state["active_page"] = page_name
        st.rerun()


def _status_tone(status: str) -> StatusTone:
    normalized = status.strip().lower()
    if normalized in {"completed", "success", "jobs_retrieved", "ready"}:
        return "success"
    if normalized in {"interrupted", "clarification_needed", "partial_failure", "skipped"}:
        return "warning"
    if normalized in {"error", "failed"}:
        return "error"
    if normalized in {"planned", "empty", "analyzed"}:
        return "indigo"
    return "neutral"


def render_sidebar(current_page: str, settings: Settings) -> str:
    """Render the dark navy navigation sidebar and return the active page."""
    with st.sidebar:
        st.markdown(
            f"""
            <div class="tms-brand">
                <div class="tms-brand-mark">
                    {lucide_icon("compass", size=18, color="#FFFFFF")}
                </div>
                <div>
                    <div class="tms-brand-title">Talent Market Scout</div>
                    <div class="tms-brand-sub">Talent Intelligence Platform</div>
                </div>
            </div>
            <div class="tms-sidebar-section">Navigation</div>
            """,
            unsafe_allow_html=True,
        )

        selected_page = current_page
        for item in NAV_ITEMS:
            is_active = item == current_page
            button_type = "primary" if is_active else "secondary"
            if st.button(
                item,
                key=f"nav_{item.lower().replace(' ', '_')}",
                type=button_type,
                use_container_width=True,
            ):
                selected_page = item
                if selected_page != current_page:
                    st.session_state["active_page"] = selected_page
                    st.rerun()

        configured_count = int(settings.is_openai_configured) + int(settings.is_adzuna_configured)
        st.markdown(
            f"""
            <div class="tms-sidebar-footer">
                <div><strong>Platform:</strong> Enterprise Intelligence</div>
                <div><strong>Providers ready:</strong> {configured_count} of 2</div>
                <div>
                    <strong>Default market:</strong> {html.escape(settings.adzuna_country.upper())}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    return selected_page


def _render_credential_notice(settings: Settings, context: str) -> None:
    """Render a clear non-blocking configuration message when credentials are absent."""
    missing = settings.get_missing_credentials()
    if not missing:
        return
    missing_list = ", ".join(missing)
    render_banner(
        title="API credentials not configured",
        body=(
            f"{context} Missing environment variables: {missing_list}. "
            "Configure them in your local .env file (see Settings for diagnostics)."
        ),
        tone="warning",
    )


def _persist_result(repo: ResearchRepository, result: AgentExecutionResult) -> None:
    """Persist an execution result to SQLite unless intake failed before request creation."""
    if result.original_request is None and result.request is None:
        return
    record = repo.save_or_update_run(result)
    st.session_state["selected_research_id"] = record.research_id


def _render_search_plan_card(plan: SearchPlan) -> None:
    """Render the structured SearchPlan inspection table."""
    render_section_title("Search Plan Review")
    render_data_table(
        headers=["Parameter", "Planned Value"],
        rows=[
            ["Primary Job Title", plan.primary_job_title],
            [
                "Alternative Titles",
                ", ".join(plan.alternative_job_titles) or "None",
            ],
            ["Locations", ", ".join(plan.locations) or "Unspecified"],
            ["Search Keywords", ", ".join(plan.search_keywords) or "None"],
            ["Seniority", plan.seniority or "Unspecified"],
            ["Work Mode", plan.work_mode or "Unspecified"],
            ["Currency", plan.currency or "Unspecified"],
            ["Search Rationale", plan.search_rationale],
        ],
    )


def _render_workflow_progress(result: AgentExecutionResult) -> None:
    """Render factual workflow stage status without fabricated progress percentages."""
    render_section_title("Research Progress")

    intake_ok = result.original_request is not None
    req_status = "Completed" if intake_ok else "Failed"

    if result.status == "interrupted":
        clarify_status = "Awaiting Clarification"
    elif result.clarification_round > 0:
        clarify_status = f"Completed ({result.clarification_round} round)"
    elif result.search_plan is not None:
        clarify_status = "Not Needed"
    else:
        clarify_status = "Pending"

    plan_status = "Completed" if result.search_plan is not None else "Pending"

    search_label_map = {
        "not_started": "Pending",
        "success": f"Completed ({len(result.retrieved_jobs)} jobs)",
        "empty": "Completed (0 jobs)",
        "partial_failure": f"Partial Failure ({len(result.retrieved_jobs)} jobs)",
        "skipped": "Skipped (Credentials Missing)",
        "failed": "Failed",
    }
    retrieval_label = search_label_map.get(result.search_status, result.search_status)

    analysis_label = (
        f"Completed ({result.market_analysis.overall_confidence} confidence)"
        if result.market_analysis is not None
        else ("Failed" if result.analysis_status == "failed" else "Pending")
    )

    report_label = (
        f"Completed ({result.market_report.report_id})"
        if result.market_report is not None
        else ("Failed" if result.report_status == "failed" else "Pending")
    )

    render_data_table(
        headers=["Workflow Stage", "Status"],
        rows=[
            ["1. Request Validation", status_badge(req_status, _status_tone(req_status))],
            [
                "2. Clarification",
                status_badge(
                    clarify_status,
                    "warning" if result.status == "interrupted" else "success",
                ),
            ],
            ["3. Search Planning", status_badge(plan_status, _status_tone(plan_status))],
            ["4. Job Retrieval", status_badge(retrieval_label, _status_tone(result.search_status))],
            [
                "5. Market Analysis",
                status_badge(analysis_label, _status_tone(result.analysis_status)),
            ],
            [
                "6. Report Generation",
                status_badge(report_label, _status_tone(result.report_status)),
            ],
        ],
        raw_html_cells=True,
    )

    for err in result.errors:
        render_banner(title="Workflow Error", body=err, tone="error")
    for warn in result.warnings:
        render_banner(title="Workflow Notice", body=warn, tone="warning")


def _render_clarification_interface(
    result: AgentExecutionResult,
    repo: ResearchRepository,
) -> None:
    """Render the LangGraph interrupt() clarification form and resume with the same thread_id."""
    payload = result.interrupt_payload
    if payload is None:
        return

    render_section_title(
        f"Clarification Required (Round {payload.round_number} of {payload.max_rounds})"
    )
    render_banner(
        title="Additional Role or Location Specificity Needed",
        body=(
            f"Thread ID: {result.thread_id} — {payload.reasoning} "
            "Provide clarifications below to resume the active LangGraph workflow."
        ),
        tone="warning",
    )

    render_data_table(
        headers=["Original Request Field", "Submitted Value"],
        rows=[
            ["Job Title / Role", payload.original_request.job_title],
            ["Location", payload.original_request.location],
            ["Seniority", payload.original_request.seniority or "Unspecified"],
            ["Work Mode", payload.original_request.work_mode or "Unspecified"],
            ["Currency", payload.original_request.currency or "Unspecified"],
        ],
    )
    st.markdown("<div style='height: 0.75rem;'></div>", unsafe_allow_html=True)

    with st.form("clarification_resume_form"):
        collected_answers: dict[str, str] = {}
        for idx, question in enumerate(payload.questions):
            st.markdown(f"**{question.question}**")
            st.caption(f"Reason: {question.reason}")
            widget_key = f"clarify_{result.thread_id}_{payload.round_number}_{idx}"
            if question.answer_type == "choice" and question.options:
                choice = st.selectbox(
                    "Select an option",
                    options=question.options,
                    key=widget_key,
                    label_visibility="collapsed",
                )
                collected_answers[question.field_name] = str(choice)
            else:
                text_val = st.text_input(
                    "Your answer",
                    key=widget_key,
                    placeholder=f"Enter clarified {question.field_name}",
                    label_visibility="collapsed",
                )
                collected_answers[question.field_name] = text_val

        resumed_submit = st.form_submit_button(
            "Submit Clarifications & Resume",
            type="primary",
        )

    if resumed_submit:
        cleaned = {k: v.strip() for k, v in collected_answers.items() if v.strip()}
        if not cleaned:
            st.error("Please provide at least one clarification answer before resuming.")
        else:
            resumed_result = resume_research_workflow(result.thread_id, cleaned)
            _persist_result(repo, resumed_result)
            st.session_state["active_result"] = resumed_result
            st.rerun()


def render_dashboard(settings: Settings) -> None:
    """Render the Dashboard landing page backed by stored research history."""
    header_col, action_col = st.columns([3, 1], gap="medium", vertical_alignment="center")
    with header_col:
        render_page_header(
            title="Dashboard",
            subtitle=(
                "Enterprise workspace for hiring-request intake, live Adzuna job retrieval, "
                "and evidence-backed market intelligence."
            ),
        )
    with action_col:
        if st.button(
            "New Market Research",
            key="dashboard_new_research_cta",
            type="primary",
            use_container_width=True,
        ):
            navigate_to("New Market Research")

    _render_credential_notice(
        settings,
        "Live AI synthesis and Adzuna job-market queries require configured API keys.",
    )

    repo = _get_repository()
    runs: list[ResearchRecordSummary] = repo.list_runs(limit=25)
    reports: list[MarketReport] = repo.list_reports(limit=25)
    total_jobs = sum(r.jobs_count for r in runs)
    configured_providers = int(settings.is_openai_configured) + int(settings.is_adzuna_configured)

    render_section_title("Platform Overview")
    render_metric_grid(
        [
            MetricCardData(
                label="Stored Research Runs",
                value=str(len(runs)),
                helper="Persisted in local SQLite storage",
                tone="indigo" if runs else "neutral",
            ),
            MetricCardData(
                label="Generated Reports",
                value=str(len(reports)),
                helper="Exportable Markdown and JSON briefs",
                tone="success" if reports else "neutral",
            ),
            MetricCardData(
                label="Retrieved Postings Analyzed",
                value=str(total_jobs),
                helper="Deduplicated postings across stored runs",
                tone="neutral",
            ),
            MetricCardData(
                label="Configured API Providers",
                value=f"{configured_providers} / 2",
                helper=f"Default Adzuna market: {settings.adzuna_country.upper()}",
                tone="success" if configured_providers == 2 else "warning",
            ),
        ]
    )

    render_section_title("Recent Research")
    if runs:
        render_data_table(
            headers=["Research ID", "Role", "Location", "Status", "Search", "Jobs", "Updated"],
            rows=[
                [
                    f"<code>{html.escape(r.research_id)}</code>",
                    html.escape(r.job_title),
                    html.escape(r.location),
                    status_badge(r.workflow_status, _status_tone(r.workflow_status)),
                    status_badge(r.search_status, _status_tone(r.search_status)),
                    str(r.jobs_count),
                    r.updated_at.strftime("%Y-%m-%d %H:%M"),
                ]
                for r in runs[:8]
            ],
            raw_html_cells=True,
        )
        st.markdown("<div style='height: 0.75rem;'></div>", unsafe_allow_html=True)
        pick_col, btn1_col, btn2_col = st.columns([2.4, 1.3, 1.3], gap="medium")
        with pick_col:
            options = [r.research_id for r in runs[:8]]
            label_map = {
                r.research_id: f"{r.job_title} — {r.location} ({r.research_id})" for r in runs[:8]
            }
            chosen_id = st.selectbox(
                "Inspect stored run",
                options=options,
                format_func=lambda rid: label_map[rid],
                key="dashboard_run_select",
                label_visibility="collapsed",
            )
        with btn1_col:
            if st.button(
                "Open Intelligence",
                key="dashboard_open_intel_btn",
                type="secondary",
                use_container_width=True,
            ):
                navigate_to("Market Intelligence", research_id=str(chosen_id))
        with btn2_col:
            if st.button(
                "Open Report",
                key="dashboard_open_report_btn",
                type="secondary",
                use_container_width=True,
            ):
                navigate_to("Reports", research_id=str(chosen_id))
    else:
        render_empty_state(
            title="No market research runs recorded yet",
            description=(
                "Start a new hiring-market research run to validate role parameters, resolve "
                "ambiguities via LangGraph clarification, query Adzuna, and generate reports."
            ),
            icon_name="folder-search",
        )
        st.markdown("<div style='height: 0.75rem;'></div>", unsafe_allow_html=True)
        btn_col, _ = st.columns([1.4, 3.6])
        with btn_col:
            if st.button(
                "Start New Market Research",
                key="empty_state_new_research_btn",
                type="secondary",
                use_container_width=True,
            ):
                navigate_to("New Market Research")

    render_section_title("Available Reports")
    if reports:
        render_data_table(
            headers=["Report ID", "Target Role", "Sample Size", "Mode", "Generated"],
            rows=[
                [
                    f"<code>{html.escape(rep.report_id)}</code>",
                    html.escape(rep.research_scope.primary_job_title),
                    str(rep.research_scope.sample_size),
                    status_badge(rep.generation_mode, "indigo"),
                    rep.created_at.strftime("%Y-%m-%d %H:%M"),
                ]
                for rep in reports[:5]
            ],
            raw_html_cells=True,
        )
    else:
        render_empty_state(
            title="No market reports available yet",
            description=(
                "Completed research runs automatically generate downloadable Markdown and "
                "JSON briefs."
            ),
            icon_name="file-text",
        )


def render_new_market_research(settings: Settings) -> None:
    """Render the hiring-request intake form, LangGraph workflow progress, and clarification UI."""
    render_page_header(
        title="New Market Research",
        subtitle=(
            "Submit a hiring request to run clarity assessment, human-in-the-loop clarification, "
            "search planning, Adzuna retrieval, market analysis, and report generation."
        ),
    )

    _render_credential_notice(
        settings,
        (
            "Without Adzuna keys, the workflow still plans, analyzes, and reports with "
            "retrieval skipped."
        ),
    )

    with st.form("hiring_request_form", clear_on_submit=False):
        row1_col1, row1_col2 = st.columns(2, gap="medium")
        with row1_col1:
            job_title = st.text_input(
                "Job title / role *",
                placeholder="e.g., Python Developer",
                key="form_job_title",
            )
        with row1_col2:
            location = st.text_input(
                "Location *",
                placeholder="e.g., Bengaluru, India",
                key="form_location",
            )

        row2_col1, row2_col2, row2_col3 = st.columns(3, gap="medium")
        with row2_col1:
            seniority = st.selectbox(
                "Seniority (optional)",
                options=list(SENIORITY_OPTIONS),
                index=0,
                key="form_seniority",
            )
        with row2_col2:
            work_mode = st.selectbox(
                "Work mode (optional)",
                options=list(WORK_MODE_OPTIONS),
                index=0,
                key="form_work_mode",
            )
        with row2_col3:
            currency = st.selectbox(
                "Currency (optional)",
                options=list(CURRENCY_OPTIONS),
                index=0,
                key="form_currency",
            )

        additional_requirements = st.text_area(
            "Additional requirements (optional)",
            placeholder="e.g., Must include FastAPI, PostgreSQL, or fintech domain notes.",
            height=80,
            key="form_additional_requirements",
        )

        submitted = st.form_submit_button(
            "Start Market Research",
            type="primary",
        )

    repo = _get_repository()

    if submitted:
        try:
            draft = HiringRequestDraft(
                job_title=job_title,
                location=location,
                seniority=seniority,
                work_mode=work_mode,
                currency=currency,
                additional_requirements=additional_requirements,
            )
        except ValidationError:
            st.error(
                "Please enter both a valid Job title / role and Location "
                "(at least 2 characters each)."
            )
        else:
            payload = draft.model_dump()
            st.session_state["last_draft"] = payload
            st.session_state["draft_requests"].append(payload)

            with st.spinner("Executing Talent Market Scout workflow..."):
                result = start_research_workflow(draft)
            _persist_result(repo, result)
            st.session_state["active_result"] = result

    active_result: AgentExecutionResult | None = st.session_state.get("active_result")
    if active_result is not None:
        if active_result.status == "interrupted":
            _render_clarification_interface(active_result, repo)
        elif active_result.status == "completed":
            render_banner(
                title=f"Research Workflow Completed (Thread {active_result.thread_id})",
                body=(
                    f"Analyzed {len(active_result.retrieved_jobs)} deduplicated posting(s) "
                    f"(search status: {active_result.search_status})."
                ),
                tone="success",
            )

        _render_workflow_progress(active_result)

        if active_result.search_plan is not None:
            _render_search_plan_card(active_result.search_plan)

        if active_result.status == "completed":
            st.markdown("<div style='height: 0.75rem;'></div>", unsafe_allow_html=True)
            nav1, nav2, nav3 = st.columns([1.4, 1.4, 2.2], gap="medium")
            with nav1:
                if st.button(
                    "View Market Intelligence",
                    key="goto_market_intel_btn",
                    type="primary",
                    use_container_width=True,
                ):
                    navigate_to(
                        "Market Intelligence",
                        research_id=active_result.research_id,
                    )
            with nav2:
                if st.button(
                    "View Full Report",
                    key="goto_reports_btn",
                    type="secondary",
                    use_container_width=True,
                ):
                    navigate_to("Reports", research_id=active_result.research_id)
            with nav3:
                if st.button(
                    "Clear Active Run View",
                    key="clear_active_run_btn",
                    type="secondary",
                    use_container_width=True,
                ):
                    st.session_state["active_result"] = None
                    st.rerun()


def render_research_history() -> None:
    """Render persistent SQLite research history with navigation to inspect runs."""
    render_page_header(
        title="Research History",
        subtitle="Persistent audit log of hiring-request research runs, statuses, and reports.",
    )

    repo = _get_repository()
    runs = repo.list_runs(limit=100)

    if not runs:
        render_empty_state(
            title="No research history recorded yet",
            description=(
                "Run a hiring-request workflow in New Market Research to persist requests, "
                "retrieved postings, market analyses, and reports."
            ),
            icon_name="history",
        )
        return

    render_data_table(
        headers=[
            "Research ID",
            "Role",
            "Location",
            "Workflow",
            "Search",
            "Analysis",
            "Report",
            "Jobs",
            "Updated",
        ],
        rows=[
            [
                f"<code>{html.escape(r.research_id)}</code>",
                html.escape(r.job_title),
                html.escape(r.location),
                status_badge(r.workflow_status, _status_tone(r.workflow_status)),
                status_badge(r.search_status, _status_tone(r.search_status)),
                status_badge(r.analysis_status, _status_tone(r.analysis_status)),
                status_badge(r.report_status, _status_tone(r.report_status)),
                str(r.jobs_count),
                r.updated_at.strftime("%Y-%m-%d %H:%M"),
            ]
            for r in runs
        ],
        raw_html_cells=True,
    )

    st.markdown("<div style='height: 0.75rem;'></div>", unsafe_allow_html=True)
    sel_col, btn1_col, btn2_col = st.columns([2.4, 1.3, 1.3], gap="medium")
    with sel_col:
        options = [r.research_id for r in runs]
        labels = {r.research_id: f"{r.job_title} — {r.location} ({r.research_id})" for r in runs}
        selected_id = st.selectbox(
            "Select research run",
            options=options,
            format_func=lambda rid: labels[rid],
            key="history_select_run",
            label_visibility="collapsed",
        )
    with btn1_col:
        if st.button(
            "Inspect Intelligence",
            key="history_inspect_intel_btn",
            type="primary",
            use_container_width=True,
        ):
            navigate_to("Market Intelligence", research_id=str(selected_id))
    with btn2_col:
        if st.button(
            "Inspect Report",
            key="history_inspect_report_btn",
            type="secondary",
            use_container_width=True,
        ):
            navigate_to("Reports", research_id=str(selected_id))


def _render_frequency_chart(entries: list[FrequencyEntry], value_col: str) -> None:
    """Render a clean Streamlit bar chart from non-empty FrequencyEntry items."""
    if not entries:
        return
    df = pd.DataFrame(
        {
            "Category": [entry.label for entry in entries[:10]],
            value_col: [entry.count for entry in entries[:10]],
        }
    ).set_index("Category")
    st.bar_chart(df, color=TOKENS["indigo"])


def _render_skill_chart(skills: list[SkillDemandItem]) -> None:
    """Render a clean Streamlit bar chart for top extracted technical skills."""
    if not skills:
        return
    df = pd.DataFrame(
        {
            "Skill": [item.skill for item in skills[:12]],
            "Postings": [item.posting_count for item in skills[:12]],
        }
    ).set_index("Skill")
    st.bar_chart(df, color=TOKENS["navy"])


def render_market_intelligence(settings: Settings) -> None:
    """Render analytical market intelligence views strictly from real analyzed runs."""
    render_page_header(
        title="Market Intelligence",
        subtitle=(
            "Empirical job-posting volume, salary benchmarks, skill demand, employer counts, "
            "and geographic distribution from analyzed research runs."
        ),
    )

    repo = _get_repository()
    runs = repo.list_runs(limit=50)
    if not runs:
        if not settings.is_adzuna_configured:
            _render_credential_notice(
                settings,
                "Configure Adzuna credentials to retrieve live postings for analysis.",
            )
        render_empty_state(
            title="No analyzed market intelligence yet",
            description=(
                "Complete a research run in New Market Research to inspect real posting volume, "
                "salary disclosure rates, technical skills, and employer demand."
            ),
            icon_name="bar-chart-3",
        )
        return

    run_ids = [r.research_id for r in runs]
    default_id = st.session_state.get("selected_research_id")
    default_index = run_ids.index(default_id) if default_id in run_ids else 0
    labels = {r.research_id: f"{r.job_title} — {r.location} ({r.research_id})" for r in runs}

    chosen_id = st.selectbox(
        "Analyzed Research Run",
        options=run_ids,
        index=default_index,
        format_func=lambda rid: labels[rid],
        key="intel_run_selector",
    )
    st.session_state["selected_research_id"] = chosen_id

    record: ResearchRecord | None = repo.get_run(str(chosen_id))
    if record is None or record.market_analysis is None:
        render_empty_state(
            title="Analysis unavailable for this run",
            description=(
                "This research run does not have a completed MarketAnalysisResult yet "
                "(it may still be awaiting clarification or have failed during retrieval)."
            ),
            icon_name="bar-chart-3",
        )
        return

    analysis: MarketAnalysisResult = record.market_analysis
    salary = analysis.salary_analysis
    skills = analysis.skill_analysis
    demand = analysis.demand_analysis

    render_metric_grid(
        [
            MetricCardData(
                label="Deduplicated Postings",
                value=str(analysis.sample_size),
                helper=f"Core field coverage: {analysis.data_coverage_pct}%",
                tone="indigo" if analysis.sample_size > 0 else "neutral",
            ),
            MetricCardData(
                label="Salary Disclosure Rate",
                value=f"{salary.salary_disclosure_rate_pct}%",
                helper=f"{salary.postings_with_salary} of {salary.total_postings} postings",
                tone="success" if salary.postings_with_salary > 0 else "warning",
            ),
            MetricCardData(
                label="Confirmed vs Predicted",
                value=f"{salary.confirmed_salary_postings} / {salary.predicted_salary_postings}",
                helper="Confirmed / algorithmically predicted",
                tone="neutral",
            ),
            MetricCardData(
                label="Evidence Confidence",
                value=analysis.overall_confidence.title(),
                helper=f"{skills.total_unique_skills} unique technical skills matched",
                tone="success"
                if analysis.overall_confidence in {"moderate", "high"}
                else "warning",
            ),
        ]
    )

    for warn in analysis.warnings:
        render_banner(title="Reliability & Data Notice", body=warn, tone="warning")

    if analysis.sample_size == 0:
        render_empty_state(
            title="Zero postings analyzed for this run",
            description=analysis.reliability_summary,
            icon_name="bar-chart-3",
        )
        return

    render_section_title("Salary Benchmarks (Grouped Strictly by Currency & Prediction Status)")
    if salary.by_currency:
        salary_rows: list[list[str]] = []
        for group in salary.by_currency:
            if group.confirmed_stats:
                cs = group.confirmed_stats
                salary_rows.append(
                    [
                        group.currency,
                        status_badge("Confirmed", "success"),
                        str(cs.sample_size),
                        f"{cs.min_salary:,.0f}" if cs.min_salary is not None else "N/A",
                        f"{cs.max_salary:,.0f}" if cs.max_salary is not None else "N/A",
                        f"{cs.average_salary:,.0f}" if cs.average_salary is not None else "N/A",
                        f"{cs.median_salary:,.0f}" if cs.median_salary is not None else "N/A",
                    ]
                )
            if group.predicted_stats:
                ps = group.predicted_stats
                salary_rows.append(
                    [
                        group.currency,
                        status_badge("Predicted (Estimated)", "warning"),
                        str(ps.sample_size),
                        f"{ps.min_salary:,.0f}" if ps.min_salary is not None else "N/A",
                        f"{ps.max_salary:,.0f}" if ps.max_salary is not None else "N/A",
                        f"{ps.average_salary:,.0f}" if ps.average_salary is not None else "N/A",
                        f"{ps.median_salary:,.0f}" if ps.median_salary is not None else "N/A",
                    ]
                )
            if group.unspecified_status_stats:
                us = group.unspecified_status_stats
                salary_rows.append(
                    [
                        group.currency,
                        status_badge("Flag Unspecified", "neutral"),
                        str(us.sample_size),
                        f"{us.min_salary:,.0f}" if us.min_salary is not None else "N/A",
                        f"{us.max_salary:,.0f}" if us.max_salary is not None else "N/A",
                        f"{us.average_salary:,.0f}" if us.average_salary is not None else "N/A",
                        f"{us.median_salary:,.0f}" if us.median_salary is not None else "N/A",
                    ]
                )
        render_data_table(
            headers=["Currency", "Type", "Sample", "Min", "Max", "Average", "Median"],
            rows=salary_rows,
            raw_html_cells=True,
        )
    else:
        render_empty_state(
            title="No salary data disclosed",
            description="None of the retrieved postings included salary_min or salary_max values.",
            icon_name="info",
        )

    col_left, col_right = st.columns(2, gap="medium")
    with col_left:
        render_section_title("Most Requested Technical Skills")
        if skills.top_skills:
            _render_skill_chart(skills.top_skills)
            render_data_table(
                headers=["Rank", "Skill", "Category", "Postings", "Share"],
                rows=[
                    [
                        str(s.rank),
                        s.skill,
                        s.category.replace("_", " ").title(),
                        str(s.posting_count),
                        f"{s.demand_pct}%",
                    ]
                    for s in skills.top_skills[:12]
                ],
            )
        else:
            render_empty_state(
                title="No recognized skills extracted",
                description="No curated technical skills matched job titles or descriptions.",
                icon_name="info",
            )

    with col_right:
        render_section_title("Top Hiring Employers")
        if demand.top_employers:
            _render_frequency_chart(demand.top_employers, "Postings")
            render_data_table(
                headers=["Employer", "Postings", "Share"],
                rows=[
                    [e.label, str(e.count), f"{e.percentage}%"] for e in demand.top_employers[:10]
                ],
            )
        else:
            render_empty_state(
                title="No employer names disclosed",
                description="Retrieved postings omitted company names.",
                icon_name="info",
            )

    loc_col, title_col = st.columns(2, gap="medium")
    with loc_col:
        render_section_title("Location-Wise Demand")
        if demand.location_demand:
            _render_frequency_chart(demand.location_demand, "Postings")
            render_data_table(
                headers=["Location", "Postings", "Share"],
                rows=[
                    [loc.label, str(loc.count), f"{loc.percentage}%"]
                    for loc in demand.location_demand[:10]
                ],
            )
    with title_col:
        render_section_title("Job Title Demand")
        if demand.top_job_titles:
            _render_frequency_chart(demand.top_job_titles, "Postings")
            render_data_table(
                headers=["Job Title", "Postings", "Share"],
                rows=[
                    [t.label, str(t.count), f"{t.percentage}%"] for t in demand.top_job_titles[:10]
                ],
            )

    sen_col, wm_col = st.columns(2, gap="medium")
    with sen_col:
        render_section_title("Seniority Distribution")
        if demand.seniority_distribution:
            _render_frequency_chart(demand.seniority_distribution, "Postings")
            render_data_table(
                headers=["Seniority Cue", "Postings", "Share"],
                rows=[
                    [s.label, str(s.count), f"{s.percentage}%"]
                    for s in demand.seniority_distribution
                ],
            )
    with wm_col:
        render_section_title("Work-Mode Distribution")
        if demand.work_mode_distribution:
            _render_frequency_chart(demand.work_mode_distribution, "Postings")
            render_data_table(
                headers=["Work Mode Cue", "Postings", "Share"],
                rows=[
                    [w.label, str(w.count), f"{w.percentage}%"]
                    for w in demand.work_mode_distribution
                ],
            )


def render_reports(settings: Settings) -> None:
    """Render stored market reports with metadata, Markdown viewer, and MD/JSON downloads."""
    render_page_header(
        title="Reports",
        subtitle="Structured 13-section market intelligence briefs with Markdown and JSON export.",
    )

    repo = _get_repository()
    reports = repo.list_reports(limit=50)
    if not reports:
        if not settings.is_openai_configured:
            _render_credential_notice(
                settings,
                (
                    "OpenAI enables narrative synthesis; deterministic fallback reports also "
                    "work offline."
                ),
            )
        render_empty_state(
            title="No generated reports yet",
            description=(
                "Complete a workflow in New Market Research to generate and store Markdown and "
                "JSON talent market intelligence reports."
            ),
            icon_name="file-text",
        )
        return

    report_ids = [rep.report_id for rep in reports]
    selected_rid = st.session_state.get("selected_research_id")
    default_idx = 0
    if selected_rid:
        selected_record = repo.get_run(str(selected_rid))
        if selected_record and selected_record.market_report:
            if selected_record.market_report.report_id in report_ids:
                default_idx = report_ids.index(selected_record.market_report.report_id)

    labels = {
        rep.report_id: (
            f"{rep.research_scope.primary_job_title} "
            f"({rep.research_scope.sample_size} postings) — {rep.report_id}"
        )
        for rep in reports
    }
    chosen_report_id = st.selectbox(
        "Select Market Report",
        options=report_ids,
        index=default_idx,
        format_func=lambda rid: labels[rid],
        key="reports_selector",
    )

    active_report = next(rep for rep in reports if rep.report_id == chosen_report_id)

    render_section_title("Report Metadata")
    render_data_table(
        headers=["Attribute", "Value"],
        rows=[
            ["Report ID", f"<code>{html.escape(active_report.report_id)}</code>"],
            ["Generated At", active_report.created_at.strftime("%Y-%m-%d %H:%M UTC")],
            ["Target Role", html.escape(active_report.research_scope.primary_job_title)],
            [
                "Locations",
                html.escape(", ".join(active_report.research_scope.locations) or "Unspecified"),
            ],
            ["Sample Size", str(active_report.research_scope.sample_size)],
            ["Narrative Mode", status_badge(active_report.generation_mode, "indigo")],
            [
                "Search Status",
                status_badge(
                    active_report.research_scope.search_status,
                    _status_tone(active_report.research_scope.search_status),
                ),
            ],
        ],
        raw_html_cells=True,
    )

    st.markdown("<div style='height: 0.75rem;'></div>", unsafe_allow_html=True)
    dl_col1, dl_col2, _ = st.columns([1.4, 1.4, 2.2], gap="medium")
    with dl_col1:
        st.download_button(
            label="Download Markdown (.md)",
            data=active_report.markdown_content,
            file_name=f"{active_report.report_id}.md",
            mime="text/markdown",
            use_container_width=True,
        )
    with dl_col2:
        st.download_button(
            label="Download JSON (.json)",
            data=active_report.model_dump_json(indent=2),
            file_name=f"{active_report.report_id}.json",
            mime="application/json",
            use_container_width=True,
        )

    render_section_title("Markdown Report Viewer")
    with st.container(border=True):
        st.markdown(active_report.markdown_content)


def render_settings(settings: Settings) -> None:
    """Render the Settings diagnostics page without revealing secrets."""
    render_page_header(
        title="Settings",
        subtitle="Non-sensitive runtime configuration diagnostics and storage paths.",
    )

    reports_dir = os.getenv("TMS_REPORTS_DIR", "").strip() or "reports"
    render_section_title("Environment & Storage Diagnostics")
    render_data_table(
        headers=["Variable / Setting", "Status / Value", "Purpose"],
        rows=[
            [
                "OPENAI_API_KEY",
                status_badge(
                    "Configured" if settings.is_openai_configured else "Not configured",
                    "success" if settings.is_openai_configured else "warning",
                ),
                "Authenticates OpenAI API calls for clarity assessment and report narratives.",
            ],
            [
                "OPENAI_MODEL",
                f"<code>{html.escape(settings.openai_model)}</code>",
                "Target OpenAI chat model identifier.",
            ],
            [
                "ADZUNA_APP_ID",
                status_badge(
                    "Configured" if settings.adzuna_app_id else "Not configured",
                    "success" if settings.adzuna_app_id else "warning",
                ),
                "Adzuna Jobs API application identifier.",
            ],
            [
                "ADZUNA_APP_KEY",
                status_badge(
                    "Configured" if settings.adzuna_app_key else "Not configured",
                    "success" if settings.adzuna_app_key else "warning",
                ),
                "Adzuna Jobs API secret application key.",
            ],
            [
                "ADZUNA_COUNTRY",
                f"<code>{html.escape(settings.adzuna_country)}</code>",
                "Default Adzuna regional market code (defaults to 'in').",
            ],
            [
                "SQLite Database Path",
                f"<code>{html.escape(str(get_default_db_path()))}</code>",
                "Local research history and artifact metadata store.",
            ],
            [
                "Reports Export Directory",
                f"<code>{html.escape(reports_dir)}</code>",
                "Local storage directory for generated Markdown and JSON reports.",
            ],
        ],
        raw_html_cells=True,
    )

    render_section_title("Local Setup Instructions")
    st.markdown(
        """
        <div class="tms-card">
            <div style="font-size: 0.875rem; color: #202B3C; line-height: 1.6;">
                Copy <code>.env.example</code> to <code>.env</code> in the project root and
                populate your credentials locally. The <code>.env</code> file is excluded by
                <code>.gitignore</code> and must never be committed.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.code(
        "OPENAI_API_KEY=your_openai_api_key_here\n"
        "OPENAI_MODEL=gpt-4o-mini\n"
        "ADZUNA_APP_ID=your_adzuna_app_id_here\n"
        "ADZUNA_APP_KEY=your_adzuna_app_key_here\n"
        "ADZUNA_COUNTRY=in\n",
        language="dotenv",
    )
