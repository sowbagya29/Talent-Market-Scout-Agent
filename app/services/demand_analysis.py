"""Demand analysis service for job titles, locations, seniority, work mode, and employers."""

from __future__ import annotations

import re
from collections import Counter

from app.models.job_posting import JobPosting
from app.models.market_analysis import (
    ConfidenceIndicator,
    DemandAnalysisResult,
    FrequencyEntry,
)

_METHODOLOGY = (
    "Demand distributions are computed directly from normalized JobPosting records. Job titles, "
    "locations, and employers retain observed labels without merging distinct entities; "
    "title patterns, seniority, and work modes are classified conservatively from explicit cues."
)

_SENIORITY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Intern / Trainee", re.compile(r"\b(intern|internship|trainee|apprentice)\b", re.I)),
    ("Director / Executive", re.compile(r"\b(director|vp|vice president|head of|chief)\b", re.I)),
    (
        "Lead / Manager",
        re.compile(r"\b(lead|manager|engineering manager|team lead|tech lead)\b", re.I),
    ),
    ("Staff / Principal", re.compile(r"\b(staff|principal|distinguished|architect)\b", re.I)),
    ("Senior", re.compile(r"\b(senior|sr\.?|iii|iv)\b", re.I)),
    ("Mid-Level", re.compile(r"\b(mid[\s-]?level|intermediate|ii)\b", re.I)),
    (
        "Junior / Entry",
        re.compile(r"\b(junior|jr\.?|entry[\s-]?level|fresher|associate|graduate)\b", re.I),
    ),
)

_WORK_MODE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Hybrid", re.compile(r"\bhybrid\b", re.I)),
    ("Remote", re.compile(r"\b(remote|work from home|wfh|telecommute)\b", re.I)),
    ("On-site", re.compile(r"\b(on[\s-]?site|onsite|in[\s-]?office|work from office)\b", re.I)),
)


def _confidence_for_sample(total: int) -> ConfidenceIndicator:
    if total < 3:
        return "insufficient"
    if total < 10:
        return "low"
    if total < 25:
        return "moderate"
    return "high"


def _to_frequency_list(counter: Counter[str], total: int, limit: int = 15) -> list[FrequencyEntry]:
    if total <= 0:
        return []
    ordered = sorted(counter.items(), key=lambda item: (-item[1], item[0].lower()))[:limit]
    return [
        FrequencyEntry(
            label=label,
            count=count,
            percentage=round((count / total) * 100.0, 1),
        )
        for label, count in ordered
    ]


def _classify_title_pattern(title: str) -> str:
    """Group structural title modifiers conservatively without merging unrelated roles."""
    cleaned = " ".join(title.strip().split())
    lower = cleaned.lower()
    if any(term in lower for term in ("full stack", "full-stack", "fullstack")):
        return "Full-Stack Role Variants"
    if any(term in lower for term in ("backend", "back-end", "server-side", "api")):
        return "Backend / Server-Side Variants"
    if any(term in lower for term in ("frontend", "front-end", "ui ")):
        return "Frontend / UI Variants"
    if any(term in lower for term in ("machine learning", "ml ", "ai ", "llm", "genai")):
        return "AI / Machine Learning Variants"
    if "data" in lower:
        return "Data Role Variants"
    if any(term in lower for term in ("devops", "sre", "platform", "cloud", "infrastructure")):
        return "Cloud / Platform / DevOps Variants"
    if any(term in lower for term in ("qa", "test", "sdet", "quality")):
        return "Quality / Test Engineering Variants"
    return "General / Core Role Titles"


def _infer_seniority(posting: JobPosting) -> str:
    """Classify seniority conservatively from explicit title/description cues."""
    title_text = posting.title
    for label, pattern in _SENIORITY_PATTERNS:
        if pattern.search(title_text):
            return label

    desc_text = posting.description or ""
    for label, pattern in _SENIORITY_PATTERNS:
        if pattern.search(desc_text):
            return label

    return "Not specified"


def _infer_work_mode(posting: JobPosting) -> str:
    """Classify work mode conservatively from explicit title, location, or description cues."""
    combined = f"{posting.title}\n{posting.location or ''}\n{posting.description or ''}"
    for label, pattern in _WORK_MODE_PATTERNS:
        if pattern.search(combined):
            return label
    return "Not specified"


def analyze_demand(postings: list[JobPosting]) -> DemandAnalysisResult:
    """Compute title, location, seniority, work-mode, and employer demand distributions."""
    total = len(postings)
    if total == 0:
        return DemandAnalysisResult(
            total_postings=0,
            methodology=_METHODOLOGY,
            warnings=["No job postings provided; demand analysis cannot be computed."],
            confidence_indicator="insufficient",
        )

    title_counter: Counter[str] = Counter()
    pattern_counter: Counter[str] = Counter()
    location_counter: Counter[str] = Counter()
    seniority_counter: Counter[str] = Counter()
    work_mode_counter: Counter[str] = Counter()
    employer_counter: Counter[str] = Counter()

    undisclosed_employers = 0
    undisclosed_locations = 0

    for posting in postings:
        title_counter[posting.title] += 1
        pattern_counter[_classify_title_pattern(posting.title)] += 1

        if posting.location:
            location_counter[posting.location] += 1
        else:
            undisclosed_locations += 1
            location_counter["Not specified"] += 1

        if posting.company:
            employer_counter[posting.company] += 1
        else:
            undisclosed_employers += 1

        seniority_counter[_infer_seniority(posting)] += 1
        work_mode_counter[_infer_work_mode(posting)] += 1

    warnings: list[str] = []
    if total < 10:
        warnings.append(
            f"Small sample size ({total} posting(s)); observed title and employer rankings "
            "reflect retrieved listings only and not the entire labour market."
        )
    if undisclosed_employers > 0:
        warnings.append(
            f"{undisclosed_employers} of {total} posting(s) did not disclose an employer name."
        )
    if undisclosed_locations > 0:
        warnings.append(
            f"{undisclosed_locations} of {total} posting(s) did not specify a location."
        )

    return DemandAnalysisResult(
        total_postings=total,
        top_job_titles=_to_frequency_list(title_counter, total, limit=15),
        alternative_title_patterns=_to_frequency_list(pattern_counter, total, limit=10),
        location_demand=_to_frequency_list(location_counter, total, limit=15),
        seniority_distribution=_to_frequency_list(seniority_counter, total, limit=10),
        work_mode_distribution=_to_frequency_list(work_mode_counter, total, limit=10),
        top_employers=_to_frequency_list(employer_counter, total, limit=15),
        undisclosed_employer_count=undisclosed_employers,
        undisclosed_location_count=undisclosed_locations,
        methodology=_METHODOLOGY,
        warnings=warnings,
        confidence_indicator=_confidence_for_sample(total),
    )
