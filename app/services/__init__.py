"""Application service layer for retrieval, analysis, reporting, and persistence."""

from app.services.adzuna_client import ADZUNA_BASE_URL, AdzunaClient, AdzunaClientError
from app.services.deduplication import build_deduplication_key, deduplicate_postings
from app.services.demand_analysis import analyze_demand
from app.services.job_search import JobSearchService, search_jobs_for_plan
from app.services.market_analysis import analyze_market
from app.services.persistence import DEFAULT_DB_PATH, ResearchRepository
from app.services.report_generator import (
    generate_market_report,
    render_markdown_report,
    sanitize_report_identifier,
)
from app.services.salary_analysis import analyze_salaries
from app.services.skill_extraction import extract_skills, extract_skills_from_text

__all__ = [
    "ADZUNA_BASE_URL",
    "AdzunaClient",
    "AdzunaClientError",
    "DEFAULT_DB_PATH",
    "JobSearchService",
    "ResearchRepository",
    "analyze_demand",
    "analyze_market",
    "analyze_salaries",
    "build_deduplication_key",
    "deduplicate_postings",
    "extract_skills",
    "extract_skills_from_text",
    "generate_market_report",
    "render_markdown_report",
    "sanitize_report_identifier",
    "search_jobs_for_plan",
]
