"""Market intelligence report generator producing Markdown and JSON exports."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import uuid4

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from app.config import Settings, get_settings
from app.models.hiring_request import HiringRequestDraft
from app.models.job_posting import JobPosting, JobSearchSummary
from app.models.market_analysis import MarketAnalysisResult
from app.models.market_report import (
    MarketReport,
    ReportNarrativePayload,
    ReportScope,
    ReportSourceLink,
)
from app.models.search_plan import SearchPlan

_DEFAULT_REPORTS_DIR = Path("reports")

_NARRATIVE_SYSTEM_PROMPT = (
    "You are an enterprise talent market intelligence analyst. Write concise, evidence-based "
    "narrative sections strictly grounded in the provided MarketAnalysisResult statistics.\n"
    "Rules:\n"
    "1. Never invent, extrapolate, or modify any numbers, percentages, employers, or skills.\n"
    "2. Explicitly distinguish observed posting data from analytical interpretation.\n"
    "3. When sample size is small or salary disclosure is low/predicted-only, state that clearly.\n"
    "4. Do not mention unavailable metrics as if they were measured."
)


def sanitize_report_identifier(raw_id: str) -> str:
    """Validate and sanitize a report identifier for safe local filesystem storage."""
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "-", raw_id.strip()).strip("-")
    if not cleaned:
        raise ValueError("Report identifier must contain alphanumeric characters.")
    if len(cleaned) > 80:
        cleaned = cleaned[:80].rstrip("-")
    return cleaned


def _resolve_safe_export_path(reports_dir: Path, filename: str) -> Path:
    """Resolve filename inside reports_dir and prevent path traversal."""
    if "/" in filename or "\\" in filename or ".." in filename:
        raise ValueError(f"Unsafe report filename: {filename!r}")
    base_dir = reports_dir.resolve()
    base_dir.mkdir(parents=True, exist_ok=True)
    target = (base_dir / filename).resolve()
    if target.parent != base_dir:
        raise ValueError(f"Resolved path escapes reports directory: {target}")
    return target


def _build_deterministic_narrative(
    scope: ReportScope,
    analysis: MarketAnalysisResult,
) -> ReportNarrativePayload:
    """Build factual narrative sections without external LLM calls."""
    n = analysis.sample_size
    demand = analysis.demand_analysis
    salary = analysis.salary_analysis
    skills = analysis.skill_analysis

    if n == 0:
        exec_summary = (
            f"No job postings were available for '{scope.primary_job_title}' across "
            f"{', '.join(scope.locations)} (search status: {scope.search_status}). "
            "Consequently, empirical demand, salary, and skill benchmarks could not be derived "
            "for this run."
        )
        demand_text = (
            "Observed demand: 0 deduplicated postings retrieved. No active employer or regional "
            "volume counts were observed."
        )
        seniority_work_text = (
            "Seniority and work-mode distributions are unavailable because 0 job postings were "
            "retrieved."
        )
        findings = [
            f"Search status concluded as '{scope.search_status}' with 0 postings analyzed.",
            (
                "No empirical salary or technical skill metrics are available without "
                "retrieved postings."
            ),
        ]
        return ReportNarrativePayload(
            executive_summary=exec_summary,
            job_market_demand=demand_text,
            seniority_and_work_mode_insights=seniority_work_text,
            key_findings=findings,
        )

    top_title = demand.top_job_titles[0] if demand.top_job_titles else None
    top_loc = demand.location_demand[0] if demand.location_demand else None
    top_emp = demand.top_employers[0] if demand.top_employers else None
    top_skill = skills.top_skills[0] if skills.top_skills else None

    exec_parts = [
        f"Observed sample: {n} deduplicated job posting(s) were analyzed for "
        f"'{scope.primary_job_title}' across {', '.join(scope.locations)} "
        f"(overall confidence: {analysis.overall_confidence}, core-field coverage: "
        f"{analysis.data_coverage_pct}%).",
        f"Salary disclosure stands at {salary.salary_disclosure_rate_pct}% "
        f"({salary.postings_with_salary} of {n} posting(s)).",
    ]
    if top_skill:
        exec_parts.append(
            f"The highest-frequency observed skill is {top_skill.skill} "
            f"({top_skill.posting_count} posting(s), {top_skill.demand_pct}%)."
        )

    demand_parts = [
        f"Across {n} retrieved posting(s), the most frequent observed title is "
        + (
            f"'{top_title.label}' ({top_title.count} posting(s), {top_title.percentage}%)."
            if top_title
            else "unavailable."
        ),
    ]
    if top_loc:
        demand_parts.append(
            f"Leading observed location: {top_loc.label} ({top_loc.count} posting(s), "
            f"{top_loc.percentage}%)."
        )
    if top_emp:
        demand_parts.append(
            f"Leading named employer in this sample: {top_emp.label} ({top_emp.count} posting(s))."
        )

    sen_summary = ", ".join(
        f"{item.label}: {item.count} ({item.percentage}%)"
        for item in demand.seniority_distribution[:4]
    )
    wm_summary = ", ".join(
        f"{item.label}: {item.count} ({item.percentage}%)"
        for item in demand.work_mode_distribution[:4]
    )
    seniority_work_text = (
        f"Observed seniority cues: {sen_summary or 'None'}. "
        f"Observed work-mode cues: {wm_summary or 'None'}. "
        "Entries marked 'Not specified' indicate the posting text omitted explicit seniority or "
        "work-mode labels."
    )

    findings = [
        (
            f"Sample reliability: {n} deduplicated posting(s) analyzed "
            f"(confidence: {analysis.overall_confidence})."
        ),
        (
            f"Salary disclosure rate: {salary.salary_disclosure_rate_pct}% "
            f"({salary.confirmed_salary_postings} confirmed, "
            f"{salary.predicted_salary_postings} predicted)."
        ),
    ]
    if skills.top_skills:
        top3 = ", ".join(f"{s.skill} ({s.demand_pct}%)" for s in skills.top_skills[:3])
        findings.append(f"Top technical skills observed: {top3}.")
    if demand.top_employers:
        findings.append(
            f"Named employers observed across {len(demand.top_employers)} distinct company entries "
            f"({demand.undisclosed_employer_count} posting(s) omitted company names)."
        )

    return ReportNarrativePayload(
        executive_summary=" ".join(exec_parts),
        job_market_demand=" ".join(demand_parts),
        seniority_and_work_mode_insights=seniority_work_text,
        key_findings=findings,
    )


def _generate_narrative_with_llm(
    scope: ReportScope,
    analysis: MarketAnalysisResult,
    settings: Settings,
) -> tuple[ReportNarrativePayload, Literal["openai", "deterministic_fallback"], str | None]:
    """Use OpenAI structured output for narrative synthesis when configured, else fallback."""
    if not settings.is_openai_configured or settings.openai_api_key is None:
        return (
            _build_deterministic_narrative(scope, analysis),
            "deterministic_fallback",
            None,
        )

    try:
        llm = ChatOpenAI(
            model=settings.openai_model,
            api_key=settings.openai_api_key.get_secret_value(),
            temperature=0,
            timeout=20.0,
            max_retries=1,
        )
        structured_llm = llm.with_structured_output(ReportNarrativePayload)
        facts_payload = {
            "scope": scope.model_dump(),
            "sample_size": analysis.sample_size,
            "data_coverage_pct": analysis.data_coverage_pct,
            "overall_confidence": analysis.overall_confidence,
            "salary_summary": {
                "disclosure_pct": analysis.salary_analysis.salary_disclosure_rate_pct,
                "confirmed_count": analysis.salary_analysis.confirmed_salary_postings,
                "predicted_count": analysis.salary_analysis.predicted_salary_postings,
                "by_currency": [c.model_dump() for c in analysis.salary_analysis.by_currency],
            },
            "top_skills": [s.model_dump() for s in analysis.skill_analysis.top_skills[:10]],
            "top_titles": [t.model_dump() for t in analysis.demand_analysis.top_job_titles[:5]],
            "top_locations": [
                loc.model_dump() for loc in analysis.demand_analysis.location_demand[:5]
            ],
            "top_employers": [e.model_dump() for e in analysis.demand_analysis.top_employers[:5]],
            "seniority_distribution": [
                s.model_dump() for s in analysis.demand_analysis.seniority_distribution
            ],
            "work_mode_distribution": [
                w.model_dump() for w in analysis.demand_analysis.work_mode_distribution
            ],
        }
        raw = structured_llm.invoke(
            [
                SystemMessage(content=_NARRATIVE_SYSTEM_PROMPT),
                HumanMessage(
                    content=(
                        "Draft the executive summary, job market demand narrative, seniority & "
                        "work-mode insights, and key findings strictly from these verified JSON "
                        f"statistics:\n{json.dumps(facts_payload, default=str)}"
                    )
                ),
            ]
        )
        narrative = (
            raw
            if isinstance(raw, ReportNarrativePayload)
            else ReportNarrativePayload.model_validate(raw)
        )
        return narrative, "openai", None
    except Exception as exc:
        warning = (
            f"OpenAI report narrative synthesis failed ({type(exc).__name__}); "
            "used deterministic fallback report generator."
        )
        return _build_deterministic_narrative(scope, analysis), "deterministic_fallback", warning


def _identify_unavailable_metrics(analysis: MarketAnalysisResult) -> list[str]:
    """List metrics that are unsupported or unavailable from the analyzed sample."""
    unavailable: list[str] = []
    if analysis.sample_size == 0:
        unavailable.append("All market metrics (0 postings retrieved in this run).")
        return unavailable

    sal = analysis.salary_analysis
    if sal.postings_with_salary == 0:
        unavailable.append("Salary benchmarks (0 postings disclosed compensation).")
    elif sal.confirmed_salary_postings == 0:
        unavailable.append(
            "Confirmed employer-stated salary benchmarks (only predicted or unflagged)."
        )

    if not analysis.demand_analysis.top_employers:
        unavailable.append("Named hiring employers (all retrieved postings omitted employer name).")

    if analysis.skill_analysis.total_unique_skills == 0:
        unavailable.append("Technical skill rankings (no recognized skills matched in text).")

    if all(
        item.label == "Not specified" for item in analysis.demand_analysis.work_mode_distribution
    ):
        unavailable.append("Work-mode breakdown (Remote/Hybrid/On-site cues absent from postings).")

    return unavailable


def render_markdown_report(report: MarketReport) -> str:
    """Render all 13 sections of a MarketReport as clean Markdown."""
    lines: list[str] = [
        f"# Talent Market Intelligence Report: {report.research_scope.primary_job_title}",
        "",
        f"- **Report ID:** `{report.report_id}`",
        f"- **Generated At:** {report.created_at.strftime('%Y-%m-%d %H:%M UTC')}",
        f"- **Narrative Mode:** `{report.generation_mode}`",
        f"- **Sample Size:** {report.research_scope.sample_size} deduplicated posting(s)",
        "",
        "## 1. Executive Summary",
        report.executive_summary,
        "",
        "## 2. Research Scope and Search Criteria",
        f"- **Primary Role:** {report.research_scope.primary_job_title}",
        (
            "- **Alternative Titles:** "
            f"{', '.join(report.research_scope.alternative_job_titles) or 'None'}"
        ),
        f"- **Locations:** {', '.join(report.research_scope.locations) or 'Unspecified'}",
        f"- **Adzuna Country:** `{report.research_scope.country.upper()}`",
        f"- **Seniority Preference:** {report.research_scope.seniority or 'Unspecified'}",
        f"- **Work Mode Preference:** {report.research_scope.work_mode or 'Unspecified'}",
        f"- **Currency Preference:** {report.research_scope.currency or 'Unspecified'}",
        f"- **Search Status:** `{report.research_scope.search_status}`",
        f"- **Search Rationale:** {report.research_scope.search_rationale or 'N/A'}",
        "",
        "## 3. Job Market Demand",
        report.job_market_demand,
        "",
        "## 4. Top Hiring Employers",
    ]

    if report.top_hiring_employers:
        lines.extend(["| Employer | Postings | Share |", "| --- | ---: | ---: |"])
        for emp in report.top_hiring_employers:
            lines.append(f"| {emp.label} | {emp.count} | {emp.percentage}% |")
    else:
        lines.append("No named hiring employers were available in the retrieved postings.")

    lines.extend(["", "## 5. Location-Wise Demand"])
    if report.location_wise_demand:
        lines.extend(["| Location | Postings | Share |", "| --- | ---: | ---: |"])
        for loc in report.location_wise_demand:
            lines.append(f"| {loc.label} | {loc.count} | {loc.percentage}% |")
    else:
        lines.append("No location demand breakdown available.")

    lines.extend(["", "## 6. Salary Benchmarks"])
    if report.salary_benchmarks.by_currency:
        for group in report.salary_benchmarks.by_currency:
            lines.append(
                f"### Currency Group: `{group.currency}` ({group.posting_count} posting(s))"
            )
            if group.confirmed_stats:
                cs = group.confirmed_stats
                lines.append(
                    f"- **Confirmed Salaries ({cs.sample_size}):** "
                    f"Min {cs.min_salary:,.2f} | Max {cs.max_salary:,.2f} | "
                    f"Avg {cs.average_salary:,.2f} | Median {cs.median_salary:,.2f}"
                )
            else:
                lines.append("- **Confirmed Salaries:** None available.")
            if group.predicted_stats:
                ps = group.predicted_stats
                lines.append(
                    f"- **Predicted Salaries ({ps.sample_size}, estimated):** "
                    f"Min {ps.min_salary:,.2f} | Max {ps.max_salary:,.2f} | "
                    f"Avg {ps.average_salary:,.2f} | Median {ps.median_salary:,.2f}"
                )
            if group.unspecified_status_stats:
                us = group.unspecified_status_stats
                lines.append(
                    f"- **Unflagged Salaries ({us.sample_size}, prediction flag omitted):** "
                    f"Min {us.min_salary:,.2f} | Max {us.max_salary:,.2f} | "
                    f"Avg {us.average_salary:,.2f} | Median {us.median_salary:,.2f}"
                )
            for note in group.notes:
                lines.append(f"- *Note:* {note}")
    else:
        lines.append("No salary figures were disclosed in the retrieved postings.")

    lines.extend(
        [
            "",
            "## 7. Salary Disclosure Rate",
            f"- **Disclosure Rate:** {report.salary_disclosure_rate_pct}% "
            f"({report.salary_benchmarks.postings_with_salary} of "
            f"{report.salary_benchmarks.total_postings} posting(s))",
            (
                "- **Confirmed Salary Postings:** "
                f"{report.salary_benchmarks.confirmed_salary_postings}"
            ),
            (
                "- **Predicted Salary Postings:** "
                f"{report.salary_benchmarks.predicted_salary_postings}"
            ),
            "",
            "## 8. In-Demand Technical Skills",
        ]
    )

    if report.in_demand_skills:
        lines.extend(
            [
                "| Rank | Skill | Category | Postings | Demand % |",
                "| ---: | --- | --- | ---: | ---: |",
            ]
        )
        for skill in report.in_demand_skills[:20]:
            lines.append(
                f"| {skill.rank} | {skill.skill} | {skill.category} | "
                f"{skill.posting_count} | {skill.demand_pct}% |"
            )
    else:
        lines.append("No technical skills were matched in the retrieved postings.")

    lines.extend(
        [
            "",
            "## 9. Seniority and Work-Mode Insights",
            report.seniority_and_work_mode_insights,
            "",
            "## 10. Key Findings",
        ]
    )
    for finding in report.key_findings:
        lines.append(f"- {finding}")

    lines.extend(["", "## 11. Data Limitations"])
    if report.data_limitations:
        for lim in report.data_limitations:
            lines.append(f"- {lim}")
    else:
        lines.append("- None recorded.")

    if report.unsupported_or_unavailable_metrics:
        lines.extend(["", "### Unavailable or Unsupported Metrics"])
        for item in report.unsupported_or_unavailable_metrics:
            lines.append(f"- {item}")

    lines.extend(
        [
            "",
            "## 12. Research Methodology",
            report.research_methodology,
            "",
            "## 13. Source Information",
        ]
    )
    if report.sources:
        for src in report.sources:
            company_txt = src.company or "Company undisclosed"
            loc_txt = src.location or "Location undisclosed"
            if src.redirect_url:
                lines.append(f"- [{src.title}]({src.redirect_url}) — {company_txt} ({loc_txt})")
            else:
                lines.append(f"- {src.title} — {company_txt} ({loc_txt}) [URL unavailable]")
    else:
        lines.append("No external job posting sources were attached to this run.")

    return "\n".join(lines) + "\n"


def generate_market_report(
    *,
    request: HiringRequestDraft,
    analysis: MarketAnalysisResult,
    postings: list[JobPosting],
    search_plan: SearchPlan | None = None,
    search_summary: JobSearchSummary | None = None,
    report_id: str | None = None,
    settings: Settings | None = None,
    reports_dir: Path | None = _DEFAULT_REPORTS_DIR,
    save_to_disk: bool = True,
) -> MarketReport:
    """Generate a validated 13-section MarketReport with optional Markdown/JSON export."""
    active_settings = settings or get_settings()
    raw_id = report_id or f"tms-report-{uuid4().hex[:10]}"
    safe_id = sanitize_report_identifier(raw_id)

    scope = ReportScope(
        primary_job_title=search_plan.primary_job_title if search_plan else request.job_title,
        alternative_job_titles=list(search_plan.alternative_job_titles) if search_plan else [],
        locations=list(search_plan.locations) if search_plan else [request.location],
        seniority=search_plan.seniority if search_plan else request.seniority,
        work_mode=search_plan.work_mode if search_plan else request.work_mode,
        currency=search_plan.currency if search_plan else request.currency,
        country=active_settings.adzuna_country,
        search_keywords=list(search_plan.search_keywords) if search_plan else [],
        search_rationale=search_plan.search_rationale if search_plan else "",
        search_status=search_summary.status if search_summary else "not_started",
        sample_size=analysis.sample_size,
    )

    narrative, gen_mode, llm_warning = _generate_narrative_with_llm(
        scope, analysis, active_settings
    )
    warnings = list(analysis.warnings)
    if llm_warning:
        warnings.append(llm_warning)

    data_limitations = list(analysis.missing_data_summary) + [
        lim for lim in analysis.warnings if lim not in analysis.missing_data_summary
    ]
    data_limitations.append(
        "Adzuna snippets represent a bounded snapshot of indexed postings and may omit "
        "full job descriptions or unpublished compensation bands."
    )

    methodology = (
        f"Workflow combined structured intake/clarification, bounded Adzuna Jobs API retrieval "
        f"({len(search_summary.queries_executed) if search_summary else 0} query set(s)), "
        "deterministic deduplication, and reproducible salary/skill/demand analysis. "
        + " ".join(analysis.methodology_notes)
    )

    sources = [
        ReportSourceLink(
            job_id=p.job_id,
            title=p.title,
            company=p.company,
            location=p.location,
            redirect_url=p.redirect_url,
        )
        for p in postings[:25]
    ]

    report = MarketReport(
        report_id=safe_id,
        created_at=datetime.now(UTC),
        executive_summary=narrative.executive_summary,
        research_scope=scope,
        job_market_demand=narrative.job_market_demand,
        top_hiring_employers=list(analysis.demand_analysis.top_employers),
        location_wise_demand=list(analysis.demand_analysis.location_demand),
        salary_benchmarks=analysis.salary_analysis,
        salary_disclosure_rate_pct=analysis.salary_analysis.salary_disclosure_rate_pct,
        in_demand_skills=list(analysis.skill_analysis.top_skills),
        seniority_and_work_mode_insights=narrative.seniority_and_work_mode_insights,
        key_findings=list(narrative.key_findings),
        data_limitations=data_limitations,
        research_methodology=methodology,
        sources=sources,
        unsupported_or_unavailable_metrics=_identify_unavailable_metrics(analysis),
        generation_mode=gen_mode,
        warnings=warnings,
    )

    markdown_text = render_markdown_report(report)
    report = report.model_copy(update={"markdown_content": markdown_text})

    if save_to_disk and reports_dir is not None:
        md_path = _resolve_safe_export_path(reports_dir, f"{safe_id}.md")
        json_path = _resolve_safe_export_path(reports_dir, f"{safe_id}.json")
        md_path.write_text(markdown_text, encoding="utf-8")
        report_with_paths = report.model_copy(
            update={
                "markdown_path": str(md_path),
                "json_path": str(json_path),
            }
        )
        json_path.write_text(report_with_paths.model_dump_json(indent=2), encoding="utf-8")
        return report_with_paths

    return report
