"""LangGraph node functions for intake, clarity assessment, clarification, and planning."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from langgraph.types import interrupt
from pydantic import ValidationError

from app.agent.llm import evaluate_request_clarity
from app.agent.state import AgentState
from app.config import get_settings
from app.models.clarification import ClarificationInterruptPayload
from app.models.hiring_request import HiringRequestDraft
from app.models.job_posting import JobSearchSummary
from app.models.search_plan import SearchPlan
from app.services.job_search import search_jobs_for_plan
from app.services.market_analysis import analyze_market
from app.services.report_generator import generate_market_report

_STOP_WORDS = frozenset({"and", "or", "the", "for", "with", "in", "of", "a", "an", "to"})


def _validate_resume_answers(raw_resume: Any) -> tuple[dict[str, str], str | None]:
    """Validate and normalize resume answers returned by LangGraph interrupt()."""
    if not isinstance(raw_resume, dict):
        return {}, "Invalid resume payload: expected a dictionary mapping field names to answers."

    cleaned: dict[str, str] = {}
    for key, value in raw_resume.items():
        if not isinstance(key, str) or not key.strip():
            continue
        if value is None or isinstance(value, (dict, list, tuple, set)):
            return {}, f"Invalid answer format for field '{key}': expected a text response."
        text = str(value).strip()
        if text:
            cleaned[key.strip()] = text

    if not cleaned:
        return (
            {},
            "Invalid resume payload: at least one non-empty clarification answer is required.",
        )
    return cleaned, None


def _apply_answers_to_request(
    current_request: HiringRequestDraft,
    answers: dict[str, str],
) -> tuple[HiringRequestDraft, list[str]]:
    """Merge validated clarification answers into a normalized HiringRequestDraft."""
    updates = current_request.model_dump()
    notes: list[str] = []

    for field_name, answer_value in answers.items():
        if field_name == "job_title":
            if len(answer_value) >= 2:
                updates["job_title"] = answer_value
            else:
                notes.append("Ignored job_title clarification shorter than 2 characters.")
        elif field_name == "location":
            if answer_value.lower() == "remote":
                updates["work_mode"] = "Remote"
                if "remote" not in str(updates["location"]).lower():
                    updates["location"] = f"{updates['location']} (Remote)"
            elif len(answer_value) >= 2:
                updates["location"] = answer_value
            else:
                notes.append("Ignored location clarification shorter than 2 characters.")
        elif field_name == "seniority":
            updates["seniority"] = answer_value
        elif field_name == "work_mode":
            updates["work_mode"] = answer_value
        elif field_name == "currency":
            updates["currency"] = answer_value.upper()
        else:
            # Preserve custom specialization refinements by enriching job_title when helpful.
            if (
                "job_title" not in answers
                and answer_value.lower() not in str(updates["job_title"]).lower()
            ):
                updates["job_title"] = f"{answer_value} {updates['job_title']}".strip()

    updated_request = HiringRequestDraft.model_validate(updates)
    return updated_request, notes


def _build_alternative_titles(job_title: str) -> list[str]:
    """Generate sensible, non-inventive alternative titles for downstream search."""
    lower = job_title.lower()
    alternatives: list[str] = []

    if "developer" in lower:
        alternatives.append(re.sub(r"\bdeveloper\b", "Engineer", job_title, flags=re.IGNORECASE))
        alternatives.append(
            re.sub(r"\bdeveloper\b", "Software Engineer", job_title, flags=re.IGNORECASE)
        )
    elif "software engineer" in lower:
        alternatives.append(
            re.sub(r"\bsoftware engineer\b", "Developer", job_title, flags=re.IGNORECASE)
        )
    elif "engineer" in lower:
        alternatives.append(re.sub(r"\bengineer\b", "Developer", job_title, flags=re.IGNORECASE))

    if "backend" in lower:
        alternatives.append(re.sub(r"\bbackend\b", "Server-Side", job_title, flags=re.IGNORECASE))
    if "frontend" in lower:
        alternatives.append(re.sub(r"\bfrontend\b", "UI", job_title, flags=re.IGNORECASE))
    if "full stack" in lower or "fullstack" in lower:
        alternatives.append("Full-Stack Software Engineer")

    if "data scientist" in lower:
        alternatives.extend(["Applied Scientist", "Machine Learning Scientist"])
    elif "data engineer" in lower:
        alternatives.extend(["Analytics Engineer", "ETL Data Engineer"])
    elif "data analyst" in lower:
        alternatives.extend(["Business Intelligence Analyst", "Product Data Analyst"])

    primary_lower = job_title.strip().lower()
    deduped: list[str] = []
    seen: set[str] = {primary_lower}
    for candidate in alternatives:
        cleaned = " ".join(candidate.split())
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            deduped.append(cleaned)
    return deduped[:4]


def _extract_locations(location: str) -> list[str]:
    """Preserve primary location and extract city token when comma-separated."""
    locations = [location]
    if "," in location:
        city_part = location.split(",", 1)[0].strip()
        if city_part and city_part.lower() != location.lower():
            locations.append(city_part)
    return locations


def _extract_keywords(request: HiringRequestDraft) -> list[str]:
    """Extract structured search keywords from the validated hiring request."""
    tokens = re.findall(r"[A-Za-z0-9\+\#\.]+", request.job_title)
    keywords = [token for token in tokens if token.lower() not in _STOP_WORDS and len(token) > 1]
    if request.seniority:
        keywords.append(request.seniority)
    if request.work_mode:
        keywords.append(request.work_mode)
    return keywords


def intake_request(state: AgentState) -> dict[str, Any]:
    """Node 1: Validate and normalize the incoming hiring request."""
    raw_input = state.get("original_request")
    existing_notes = list(state.get("run_notes", []))
    existing_errors = list(state.get("errors", []))
    existing_warnings = list(state.get("warnings", []))

    try:
        normalized = (
            raw_input
            if isinstance(raw_input, HiringRequestDraft)
            else HiringRequestDraft.model_validate(raw_input)
        )
    except ValidationError as exc:
        existing_errors.append(f"Hiring request validation failed: {exc}")
        existing_notes.append("Intake failed due to invalid hiring request fields.")
        return {
            "execution_status": "failed",
            "errors": existing_errors,
            "warnings": existing_warnings,
            "run_notes": existing_notes,
        }

    max_rounds = state.get("max_clarification_rounds", 2)
    if max_rounds < 1:
        max_rounds = 1

    existing_notes.append(
        f"Intake validated request for '{normalized.job_title}' in '{normalized.location}'."
    )
    return {
        "research_id": state.get("research_id", ""),
        "original_request": normalized,
        "request": normalized,
        "clarification_questions": list(state.get("clarification_questions", [])),
        "user_answers": dict(state.get("user_answers", {})),
        "clarification_round": state.get("clarification_round", 0),
        "max_clarification_rounds": max_rounds,
        "is_request_clear": False,
        "search_plan": state.get("search_plan"),
        "retrieved_jobs": list(state.get("retrieved_jobs", [])),
        "search_metadata": state.get("search_metadata"),
        "search_status": state.get("search_status", "not_started"),
        "search_errors": list(state.get("search_errors", [])),
        "market_analysis": state.get("market_analysis"),
        "market_report": state.get("market_report"),
        "analysis_status": state.get("analysis_status", "not_started"),
        "report_status": state.get("report_status", "not_started"),
        "save_report_files": state.get("save_report_files", True),
        "reports_dir": state.get("reports_dir"),
        "execution_status": "intake_complete",
        "errors": existing_errors,
        "warnings": existing_warnings,
        "run_notes": existing_notes,
        "llm_mode": state.get("llm_mode", "deterministic_fallback"),
    }


def assess_request_clarity(state: AgentState) -> dict[str, Any]:
    """Node 2: Evaluate whether role and location are sufficiently specific."""
    current_request = state.get("request") or state["original_request"]
    notes = list(state.get("run_notes", []))
    warnings = list(state.get("warnings", []))
    current_round = state.get("clarification_round", 0)
    max_rounds = state.get("max_clarification_rounds", 2)

    assessment, llm_mode, fallback_warning = evaluate_request_clarity(
        current_request,
        user_answers=state.get("user_answers", {}),
    )
    if fallback_warning:
        warnings.append(fallback_warning)

    if assessment.is_clear:
        notes.append(
            f"Clarity assessment ({llm_mode}) marked request as clear: {assessment.reasoning}"
        )
        return {
            "is_request_clear": True,
            "clarification_questions": [],
            "assessment_reasoning": assessment.reasoning,
            "llm_mode": llm_mode,
            "execution_status": "clarified",
            "warnings": warnings,
            "run_notes": notes,
        }

    if current_round >= max_rounds:
        limit_warning = (
            f"Maximum clarification rounds ({current_round}/{max_rounds}) reached with remaining "
            f"ambiguity ({assessment.reasoning}). Proceeding to search planning with explicit "
            "assumptions based on current inputs."
        )
        warnings.append(limit_warning)
        notes.append(
            f"Clarification limit reached at round {current_round}; continuing to search plan."
        )
        return {
            "is_request_clear": False,
            "clarification_questions": assessment.questions[:3],
            "assessment_reasoning": assessment.reasoning,
            "llm_mode": llm_mode,
            "execution_status": "clarified",
            "warnings": warnings,
            "run_notes": notes,
        }

    notes.append(
        f"Clarity assessment ({llm_mode}) identified {len(assessment.questions)} clarification "
        f"question(s): {assessment.reasoning}"
    )
    return {
        "is_request_clear": False,
        "clarification_questions": assessment.questions[:3],
        "assessment_reasoning": assessment.reasoning,
        "llm_mode": llm_mode,
        "execution_status": "clarification_needed",
        "warnings": warnings,
        "run_notes": notes,
    }


def clarify_request(state: AgentState) -> dict[str, Any]:
    """Node 3: Pause execution via LangGraph interrupt() and apply resumed user answers."""
    next_round = state.get("clarification_round", 0) + 1
    current_request = state.get("request") or state["original_request"]
    original_request = state["original_request"]
    questions = list(state.get("clarification_questions", []))[:3]
    notes = list(state.get("run_notes", []))
    warnings = list(state.get("warnings", []))
    errors = list(state.get("errors", []))

    payload = ClarificationInterruptPayload(
        original_request=original_request,
        current_request=current_request,
        round_number=next_round,
        max_rounds=state.get("max_clarification_rounds", 2),
        reasoning=state.get(
            "assessment_reasoning",
            "Additional role or location specificity is needed before search planning.",
        ),
        questions=questions,
    )

    raw_resume = interrupt(payload.model_dump())

    cleaned_answers, validation_error = _validate_resume_answers(raw_resume)
    if validation_error is not None:
        errors.append(validation_error)
        notes.append(f"Clarification round {next_round} received invalid resume payload.")
        return {
            "clarification_round": next_round,
            "execution_status": "failed",
            "errors": errors,
            "warnings": warnings,
            "run_notes": notes,
        }

    updated_request, apply_notes = _apply_answers_to_request(current_request, cleaned_answers)
    warnings.extend(apply_notes)

    merged_answers = {**state.get("user_answers", {}), **cleaned_answers}
    answered_keys = ", ".join(sorted(cleaned_answers.keys()))
    notes.append(
        f"Clarification round {next_round} resumed with answers for [{answered_keys}]. "
        f"Updated request: '{updated_request.job_title}' in '{updated_request.location}'."
    )

    return {
        "request": updated_request,
        "user_answers": merged_answers,
        "clarification_round": next_round,
        "execution_status": "clarified",
        "errors": errors,
        "warnings": warnings,
        "run_notes": notes,
    }


def plan_search(state: AgentState) -> dict[str, Any]:
    """Node 4: Construct a structured SearchPlan ready for future Adzuna queries."""
    request = state.get("request") or state["original_request"]
    notes = list(state.get("run_notes", []))

    alt_titles = _build_alternative_titles(request.job_title)
    locations = _extract_locations(request.location)
    keywords = _extract_keywords(request)

    rationale_parts = [
        f"Target primary title '{request.job_title}' across location scope {', '.join(locations)}."
    ]
    if alt_titles:
        rationale_parts.append(
            f"Include {len(alt_titles)} adjacent title variant(s) to reduce false negatives."
        )
    if request.seniority or request.work_mode or request.currency:
        prefs = [
            f"seniority={request.seniority}" if request.seniority else None,
            f"work_mode={request.work_mode}" if request.work_mode else None,
            f"currency={request.currency}" if request.currency else None,
        ]
        rationale_parts.append(
            "Apply stated preferences (" + ", ".join(p for p in prefs if p) + ")."
        )
    if not state.get("is_request_clear", True) and state.get("clarification_round", 0) >= state.get(
        "max_clarification_rounds", 2
    ):
        rationale_parts.append(
            "Note: plan finalized with explicit ambiguity warnings after clarification cap."
        )

    plan = SearchPlan(
        primary_job_title=request.job_title,
        alternative_job_titles=alt_titles,
        locations=locations,
        search_keywords=keywords,
        seniority=request.seniority,
        work_mode=request.work_mode,
        currency=request.currency,
        search_rationale=" ".join(rationale_parts),
    )

    notes.append(
        f"Generated SearchPlan for '{plan.primary_job_title}' across {plan.locations} "
        f"({len(plan.alternative_job_titles)} alternative titles, {len(plan.search_keywords)} "
        "keywords)."
    )

    return {
        "search_plan": plan,
        "execution_status": "planned",
        "run_notes": notes,
    }


def retrieve_jobs(state: AgentState) -> dict[str, Any]:
    """Node 5: Execute bounded Adzuna job retrieval from the generated SearchPlan."""
    plan = state.get("search_plan")
    notes = list(state.get("run_notes", []))
    warnings = list(state.get("warnings", []))
    errors = list(state.get("errors", []))

    if plan is None:
        warnings.append("No SearchPlan present; skipped job retrieval.")
        notes.append("Job retrieval skipped because SearchPlan was missing.")
        return {
            "retrieved_jobs": [],
            "search_metadata": None,
            "search_status": "skipped",
            "search_errors": [],
            "warnings": warnings,
            "run_notes": notes,
        }

    settings = get_settings()
    if not settings.is_adzuna_configured:
        skip_summary = JobSearchSummary(
            status="skipped",
            warnings=[
                "Adzuna credentials (ADZUNA_APP_ID, ADZUNA_APP_KEY) are not configured; "
                "skipped live job retrieval."
            ],
        )
        warnings.extend(skip_summary.warnings)
        notes.append("Job retrieval skipped because Adzuna credentials are not configured.")
        return {
            "retrieved_jobs": [],
            "search_metadata": skip_summary,
            "search_status": "skipped",
            "search_errors": [],
            "warnings": warnings,
            "run_notes": notes,
        }

    summary = search_jobs_for_plan(plan, settings=settings)
    warnings.extend(summary.warnings)

    if summary.status == "failed":
        errors.extend(summary.errors)
        notes.append(
            f"Job retrieval failed across {len(summary.queries_executed)} query attempt(s)."
        )
        return {
            "retrieved_jobs": [],
            "search_metadata": summary,
            "search_status": "failed",
            "search_errors": list(summary.errors),
            "execution_status": "failed",
            "errors": errors,
            "warnings": warnings,
            "run_notes": notes,
        }

    notes.append(
        f"Retrieved {summary.deduplicated_count} deduplicated job posting(s) "
        f"(raw={summary.raw_count}, duplicates_removed={summary.duplicates_removed}, "
        f"status={summary.status})."
    )
    return {
        "retrieved_jobs": summary.postings,
        "search_metadata": summary,
        "search_status": summary.status,
        "search_errors": list(summary.errors),
        "execution_status": "jobs_retrieved",
        "warnings": warnings,
        "run_notes": notes,
    }


def analyze_market_node(state: AgentState) -> dict[str, Any]:
    """Node 6: Run deterministic salary, skill, and demand analysis on retrieved postings."""
    postings = list(state.get("retrieved_jobs", []))
    notes = list(state.get("run_notes", []))
    warnings = list(state.get("warnings", []))
    errors = list(state.get("errors", []))

    try:
        analysis = analyze_market(postings)
    except Exception as exc:
        err_msg = f"Market analysis failed ({type(exc).__name__}): {exc}"
        errors.append(err_msg)
        warnings.append("Market analysis could not be completed; upstream search data preserved.")
        notes.append(err_msg)
        return {
            "market_analysis": None,
            "analysis_status": "failed",
            "errors": errors,
            "warnings": warnings,
            "run_notes": notes,
        }

    notes.append(
        f"Market analysis completed on {analysis.sample_size} posting(s) "
        f"(confidence={analysis.overall_confidence}, coverage={analysis.data_coverage_pct}%)."
    )
    return {
        "market_analysis": analysis,
        "analysis_status": "completed",
        "warnings": warnings,
        "run_notes": notes,
    }


def generate_report_node(state: AgentState) -> dict[str, Any]:
    """Node 7: Build and optionally export the 13-section MarketReport."""
    analysis = state.get("market_analysis")
    request = state.get("request") or state["original_request"]
    postings = list(state.get("retrieved_jobs", []))
    notes = list(state.get("run_notes", []))
    warnings = list(state.get("warnings", []))
    errors = list(state.get("errors", []))

    if analysis is None:
        warnings.append("Market analysis unavailable; skipped report generation.")
        notes.append("Report generation skipped because MarketAnalysisResult was missing.")
        return {
            "market_report": None,
            "report_status": "skipped",
            "warnings": warnings,
            "run_notes": notes,
        }

    save_files = bool(state.get("save_report_files", True))
    raw_dir = state.get("reports_dir") or os.getenv("TMS_REPORTS_DIR", "").strip() or None
    reports_dir = Path(raw_dir) if raw_dir else Path("reports")
    report_id = state.get("research_id") or None

    try:
        report = generate_market_report(
            request=request,
            analysis=analysis,
            postings=postings,
            search_plan=state.get("search_plan"),
            search_summary=state.get("search_metadata"),
            report_id=report_id,
            reports_dir=reports_dir,
            save_to_disk=save_files,
        )
    except Exception as exc:
        err_msg = f"Report generation failed ({type(exc).__name__}): {exc}"
        errors.append(err_msg)
        warnings.append(
            "Report generation failed; search plan and market analysis remain available."
        )
        notes.append(err_msg)
        return {
            "market_report": None,
            "report_status": "failed",
            "errors": errors,
            "warnings": warnings,
            "run_notes": notes,
        }

    notes.append(f"Generated MarketReport '{report.report_id}' via {report.generation_mode}.")
    return {
        "market_report": report,
        "report_status": "completed",
        "warnings": warnings,
        "run_notes": notes,
    }
