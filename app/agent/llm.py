"""LLM-backed clarity evaluation with deterministic fallback when unconfigured."""

from __future__ import annotations

import re

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from app.agent.state import LLMMode
from app.config import Settings, get_settings
from app.models.clarification import ClarificationAssessment, ClarificationQuestion
from app.models.hiring_request import HiringRequestDraft

_GENERIC_ROLE_NOUNS = frozenset(
    {
        "engineer",
        "developer",
        "programmer",
        "coder",
        "analyst",
        "manager",
        "consultant",
        "architect",
        "lead",
        "associate",
        "intern",
        "coordinator",
        "executive",
        "officer",
    }
)

_UMBRELLA_ROLE_NOUNS = frozenset(
    {
        "professional",
        "specialist",
        "resource",
        "talent",
        "expert",
        "generalist",
        "worker",
        "staff",
    }
)

_SENIORITY_MODIFIERS = frozenset(
    {
        "junior",
        "jr",
        "entry",
        "mid",
        "senior",
        "sr",
        "staff",
        "principal",
        "lead",
        "chief",
        "head",
        "director",
        "vp",
        "associate",
        "intern",
        "trainee",
        "i",
        "ii",
        "iii",
        "iv",
    }
)

_BROAD_LOCATIONS = frozenset(
    {
        "india",
        "usa",
        "us",
        "u.s.",
        "u.s.a.",
        "united states",
        "united states of america",
        "uk",
        "u.k.",
        "united kingdom",
        "canada",
        "germany",
        "australia",
        "france",
        "europe",
        "apac",
        "emea",
        "latam",
        "global",
        "worldwide",
        "texas",
        "california",
        "florida",
        "illinois",
        "washington",
        "massachusetts",
        "georgia",
        "virginia",
        "north carolina",
        "karnataka",
        "maharashtra",
        "tamil nadu",
        "telangana",
        "gujarat",
        "kerala",
        "uttar pradesh",
        "ontario",
        "quebec",
        "british columbia",
    }
)

_SYSTEM_PROMPT = (
    "You are a talent market research intake analyst. Evaluate whether the provided hiring "
    "request is sufficiently specific to run targeted job-market research.\n"
    "Rules:\n"
    "1. A request is clear when the job title specifies a concrete role or technical/domain "
    "specialization (for example 'Python Developer' or 'Senior Java Backend Developer') AND the "
    "location identifies a city/metro area (or is country/region-level for an explicitly Remote "
    "role).\n"
    "2. Do NOT mark a request ambiguous merely because optional fields (seniority, work_mode, "
    "currency) are omitted when the core role and city are already clear.\n"
    "3. Mark is_clear=False when the job title is overly generic (e.g., 'Engineer', 'Developer', "
    "'Data Professional') or the location is too broad (e.g., 'Texas', 'India' for non-remote).\n"
    "4. Provide at most 3 targeted ClarificationQuestion items focused on resolving the specific "
    "ambiguities."
)


def _tokenize(text: str) -> list[str]:
    """Extract lowercase alphanumeric tokens from a string."""
    return re.findall(r"[a-z0-9\+\#\.]+", text.lower())


def _is_ambiguous_job_title(job_title: str) -> tuple[bool, bool]:
    """Return (is_ambiguous, is_umbrella_role) for a normalized job title."""
    tokens = _tokenize(job_title)
    if not tokens:
        return True, False

    if any(token in _UMBRELLA_ROLE_NOUNS for token in tokens):
        return True, True

    substantive = [
        token
        for token in tokens
        if token not in _SENIORITY_MODIFIERS and token not in _GENERIC_ROLE_NOUNS
    ]
    if not substantive:
        return True, False

    return False, False


def _is_ambiguous_location(location: str, work_mode: str | None) -> bool:
    """Return True when the location is too broad for non-remote market scoping."""
    cleaned = location.strip().lower()
    if not cleaned:
        return True
    if work_mode and work_mode.strip().lower() == "remote":
        return False
    return cleaned in _BROAD_LOCATIONS


def assess_clarity_deterministic(
    request: HiringRequestDraft,
) -> ClarificationAssessment:
    """Assess request clarity deterministically without external LLM calls."""
    questions: list[ClarificationQuestion] = []
    reasons: list[str] = []

    title_ambiguous, is_umbrella = _is_ambiguous_job_title(request.job_title)
    location_ambiguous = _is_ambiguous_location(request.location, request.work_mode)

    if title_ambiguous:
        if is_umbrella or "data" in request.job_title.lower():
            reasons.append(
                f"Job title '{request.job_title}' is an umbrella term covering multiple "
                "distinct functions."
            )
            questions.append(
                ClarificationQuestion(
                    question=(f"Which specific role should we research for '{request.job_title}'?"),
                    reason="Umbrella titles span distinct talent pools and compensation bands.",
                    field_name="job_title",
                    answer_type="choice",
                    options=[
                        "Data Engineer",
                        "Data Analyst",
                        "Data Scientist",
                        "Machine Learning Engineer",
                    ]
                    if "data" in request.job_title.lower()
                    else [
                        "Backend Software Engineer",
                        "Frontend Software Engineer",
                        "Full-Stack Engineer",
                        "DevOps / Cloud Engineer",
                    ],
                )
            )
        else:
            reasons.append(
                f"Job title '{request.job_title}' lacks a domain, discipline, or technology "
                "specialization."
            )
            questions.append(
                ClarificationQuestion(
                    question=(
                        f"What specific discipline or primary technology stack applies to "
                        f"'{request.job_title}' (for example, Python Backend Developer or "
                        "Mechanical Engineer)?"
                    ),
                    reason=(
                        "Broad titles match unrelated postings and distort market supply counts."
                    ),
                    field_name="job_title",
                    answer_type="text",
                    options=None,
                )
            )

    if location_ambiguous:
        reasons.append(
            f"Location '{request.location}' covers a broad state or country rather than a "
            "specific hiring hub."
        )
        questions.append(
            ClarificationQuestion(
                question=(
                    f"Which target city or metro area within '{request.location}' should be "
                    "prioritized (or confirm if the role is Remote)?"
                ),
                reason=(
                    "City-level scoping is required for accurate local supply and salary data."
                ),
                field_name="location",
                answer_type="text",
                options=None,
            )
        )

    if not questions:
        return ClarificationAssessment(
            is_clear=True,
            questions=[],
            reasoning=(
                f"Deterministic assessment: '{request.job_title}' in '{request.location}' "
                "provides a specific role and target geography."
            ),
        )

    return ClarificationAssessment(
        is_clear=False,
        questions=questions[:3],
        reasoning="Deterministic assessment: " + " ".join(reasons),
    )


def evaluate_request_clarity(
    request: HiringRequestDraft,
    *,
    settings: Settings | None = None,
    user_answers: dict[str, str] | None = None,
) -> tuple[ClarificationAssessment, LLMMode, str | None]:
    """Evaluate request clarity via ChatOpenAI when configured, else deterministic fallback.

    Returns (assessment, llm_mode, optional_warning).
    """
    active_settings = settings or get_settings()
    if not active_settings.is_openai_configured or active_settings.openai_api_key is None:
        return (
            assess_clarity_deterministic(request),
            "deterministic_fallback",
            None,
        )

    try:
        llm = ChatOpenAI(
            model=active_settings.openai_model,
            api_key=active_settings.openai_api_key.get_secret_value(),
            temperature=0,
            timeout=20.0,
            max_retries=1,
        )
        structured_llm = llm.with_structured_output(ClarificationAssessment)
        user_prompt = (
            f"Hiring request:\n"
            f"- job_title: {request.job_title}\n"
            f"- location: {request.location}\n"
            f"- seniority: {request.seniority or 'Unspecified'}\n"
            f"- work_mode: {request.work_mode or 'Unspecified'}\n"
            f"- currency: {request.currency or 'Unspecified'}\n"
            f"- prior_clarification_answers: {user_answers or {}}\n"
        )
        raw_result = structured_llm.invoke(
            [
                SystemMessage(content=_SYSTEM_PROMPT),
                HumanMessage(content=user_prompt),
            ]
        )
        if isinstance(raw_result, ClarificationAssessment):
            assessment = raw_result
        elif isinstance(raw_result, dict):
            raw_copy = dict(raw_result)
            if isinstance(raw_copy.get("questions"), list):
                raw_copy["questions"] = raw_copy["questions"][:3]
            assessment = ClarificationAssessment.model_validate(raw_copy)
        else:
            raise ValueError("Unexpected structured output type from OpenAI.")

        if not assessment.is_clear and not assessment.questions:
            raise ValueError("Incomplete LLM clarification response without questions.")

        return assessment, "openai", None
    except Exception as exc:
        warning = (
            f"OpenAI clarity evaluation failed ({type(exc).__name__}); "
            "used deterministic assessment fallback."
        )
        return assess_clarity_deterministic(request), "deterministic_fallback", warning
