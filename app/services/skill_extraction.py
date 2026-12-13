"""Deterministic technical skill extraction, normalization, and posting-level ranking."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass

from app.models.job_posting import JobPosting
from app.models.market_analysis import (
    CategorySkillSummary,
    ConfidenceIndicator,
    SkillAnalysisResult,
    SkillCategory,
    SkillDemandItem,
)

_CATEGORY_LABELS: dict[SkillCategory, str] = {
    "programming_languages": "Programming Languages",
    "frameworks_and_libraries": "Frameworks & Libraries",
    "databases": "Databases",
    "cloud_platforms": "Cloud Platforms",
    "devops_tools": "DevOps & Infrastructure",
    "ai_and_data": "AI & Data Technologies",
    "other_technical": "Other Technical Skills",
}

_METHODOLOGY = (
    "Skills are extracted deterministically from job titles and descriptions using normalized "
    "alias patterns across seven technical categories. Each skill is counted at most once per "
    "posting so repeated mentions do not inflate posting-level demand percentages."
)


@dataclass(frozen=True)
class _SkillRule:
    canonical: str
    category: SkillCategory
    pattern: re.Pattern[str]


def _word_pattern(expr: str, *, case_sensitive: bool = False) -> re.Pattern[str]:
    flags = 0 if case_sensitive else re.IGNORECASE
    return re.compile(rf"(?<![A-Za-z0-9\+\#]){expr}(?![A-Za-z0-9\+\#])", flags)


_SKILL_RULES: tuple[_SkillRule, ...] = (
    # Programming languages
    _SkillRule("Python", "programming_languages", _word_pattern(r"python(?:\s*3)?")),
    _SkillRule("Java", "programming_languages", _word_pattern(r"java(?:\s*\d+)?")),
    _SkillRule("JavaScript", "programming_languages", _word_pattern(r"javascript|js")),
    _SkillRule(
        "TypeScript",
        "programming_languages",
        _word_pattern(r"typescript|js/ts|ts/js"),
    ),
    _SkillRule("Golang", "programming_languages", _word_pattern(r"golang")),
    _SkillRule(
        "Golang",
        "programming_languages",
        re.compile(r"(?<![A-Za-z0-9])Go(?=[,/\s]+(?:developer|engineer|backend|lang)|\s+and\b)"),
    ),
    _SkillRule("C#", "programming_languages", _word_pattern(r"c\#|c-sharp|csharp")),
    _SkillRule("C++", "programming_languages", _word_pattern(r"c\+\+|cpp")),
    _SkillRule("Rust", "programming_languages", _word_pattern(r"rust")),
    _SkillRule("SQL", "programming_languages", _word_pattern(r"sql|t-sql|pl/sql")),
    _SkillRule("Scala", "programming_languages", _word_pattern(r"scala")),
    _SkillRule("Kotlin", "programming_languages", _word_pattern(r"kotlin")),
    _SkillRule("Swift", "programming_languages", _word_pattern(r"swift")),
    _SkillRule("PHP", "programming_languages", _word_pattern(r"php")),
    _SkillRule("Ruby", "programming_languages", _word_pattern(r"ruby")),
    # Frameworks & libraries
    _SkillRule("FastAPI", "frameworks_and_libraries", _word_pattern(r"fastapi")),
    _SkillRule("Django", "frameworks_and_libraries", _word_pattern(r"django")),
    _SkillRule("Flask", "frameworks_and_libraries", _word_pattern(r"flask")),
    _SkillRule(
        "Spring Boot",
        "frameworks_and_libraries",
        _word_pattern(r"spring\s*boot|spring\s*framework"),
    ),
    _SkillRule("React", "frameworks_and_libraries", _word_pattern(r"react(?:\.js|js)?")),
    _SkillRule("Next.js", "frameworks_and_libraries", _word_pattern(r"next(?:\.js|js)")),
    _SkillRule("Angular", "frameworks_and_libraries", _word_pattern(r"angular(?:\s*\d+)?")),
    _SkillRule("Vue.js", "frameworks_and_libraries", _word_pattern(r"vue(?:\.js|js)")),
    _SkillRule("Node.js", "frameworks_and_libraries", _word_pattern(r"node(?:\.js|js)")),
    _SkillRule("Pandas", "frameworks_and_libraries", _word_pattern(r"pandas")),
    _SkillRule("NumPy", "frameworks_and_libraries", _word_pattern(r"numpy")),
    _SkillRule("PyTorch", "frameworks_and_libraries", _word_pattern(r"pytorch")),
    _SkillRule("TensorFlow", "frameworks_and_libraries", _word_pattern(r"tensorflow")),
    _SkillRule("Scikit-learn", "frameworks_and_libraries", _word_pattern(r"scikit-learn|sklearn")),
    _SkillRule("LangChain", "frameworks_and_libraries", _word_pattern(r"langchain")),
    _SkillRule("LangGraph", "frameworks_and_libraries", _word_pattern(r"langgraph")),
    _SkillRule("GraphQL", "frameworks_and_libraries", _word_pattern(r"graphql")),
    _SkillRule("REST API", "frameworks_and_libraries", _word_pattern(r"rest(?:ful)?\s*apis?")),
    # Databases
    _SkillRule("PostgreSQL", "databases", _word_pattern(r"postgres(?:ql)?")),
    _SkillRule("MySQL", "databases", _word_pattern(r"mysql")),
    _SkillRule("MongoDB", "databases", _word_pattern(r"mongo(?:db)?")),
    _SkillRule("Redis", "databases", _word_pattern(r"redis")),
    _SkillRule("Elasticsearch", "databases", _word_pattern(r"elasticsearch|elastic\s*search")),
    _SkillRule("Cassandra", "databases", _word_pattern(r"cassandra")),
    _SkillRule("DynamoDB", "databases", _word_pattern(r"dynamodb")),
    _SkillRule("Snowflake", "databases", _word_pattern(r"snowflake")),
    _SkillRule("BigQuery", "databases", _word_pattern(r"bigquery")),
    _SkillRule("Oracle", "databases", _word_pattern(r"oracle\s*(?:db|database|sql)?")),
    _SkillRule("SQL Server", "databases", _word_pattern(r"(?:ms\s*)?sql\s*server")),
    _SkillRule("SQLite", "databases", _word_pattern(r"sqlite")),
    # Cloud platforms
    _SkillRule(
        "AWS",
        "cloud_platforms",
        _word_pattern(r"aws|amazon\s*web\s*services"),
    ),
    _SkillRule(
        "Microsoft Azure",
        "cloud_platforms",
        _word_pattern(r"(?:microsoft\s*)?azure"),
    ),
    _SkillRule(
        "Google Cloud",
        "cloud_platforms",
        _word_pattern(r"gcp|google\s*cloud(?:\s*platform)?"),
    ),
    # DevOps & infrastructure
    _SkillRule("Docker", "devops_tools", _word_pattern(r"docker")),
    _SkillRule("Kubernetes", "devops_tools", _word_pattern(r"kubernetes|k8s")),
    _SkillRule("Terraform", "devops_tools", _word_pattern(r"terraform")),
    _SkillRule("Jenkins", "devops_tools", _word_pattern(r"jenkins")),
    _SkillRule("GitHub Actions", "devops_tools", _word_pattern(r"github\s*actions")),
    _SkillRule("GitLab CI", "devops_tools", _word_pattern(r"gitlab\s*ci(?:/cd)?")),
    _SkillRule("Ansible", "devops_tools", _word_pattern(r"ansible")),
    _SkillRule("CI/CD", "devops_tools", _word_pattern(r"ci\s*/\s*cd|ci-cd")),
    _SkillRule("Prometheus", "devops_tools", _word_pattern(r"prometheus")),
    _SkillRule("Grafana", "devops_tools", _word_pattern(r"grafana")),
    _SkillRule("Linux", "devops_tools", _word_pattern(r"linux")),
    _SkillRule("Git", "devops_tools", _word_pattern(r"git")),
    # AI & data technologies
    _SkillRule("Machine Learning", "ai_and_data", _word_pattern(r"machine\s*learning|\bml\b")),
    _SkillRule("Deep Learning", "ai_and_data", _word_pattern(r"deep\s*learning")),
    _SkillRule("NLP", "ai_and_data", _word_pattern(r"nlp|natural\s*language\s*processing")),
    _SkillRule(
        "Generative AI / LLM",
        "ai_and_data",
        _word_pattern(r"generative\s*ai|genai|llms?|large\s*language\s*models?"),
    ),
    _SkillRule(
        "RAG",
        "ai_and_data",
        _word_pattern(r"retrieval[\s-]+augmented\s*generation|\brag\b"),
    ),
    _SkillRule("Apache Spark", "ai_and_data", _word_pattern(r"(?:apache\s*)?spark|pyspark")),
    _SkillRule("Apache Kafka", "ai_and_data", _word_pattern(r"(?:apache\s*)?kafka")),
    _SkillRule("Apache Airflow", "ai_and_data", _word_pattern(r"(?:apache\s*)?airflow")),
    _SkillRule("dbt", "ai_and_data", _word_pattern(r"dbt")),
    _SkillRule("ETL", "ai_and_data", _word_pattern(r"etl|elt")),
    _SkillRule("Power BI", "ai_and_data", _word_pattern(r"power\s*bi")),
    _SkillRule("Tableau", "ai_and_data", _word_pattern(r"tableau")),
    _SkillRule(
        "Data Warehousing",
        "ai_and_data",
        _word_pattern(r"data\s*warehous(?:e|ing)"),
    ),
    # Other technical skills
    _SkillRule("Microservices", "other_technical", _word_pattern(r"microservices?")),
    _SkillRule("Distributed Systems", "other_technical", _word_pattern(r"distributed\s*systems?")),
    _SkillRule("System Design", "other_technical", _word_pattern(r"system\s*design")),
    _SkillRule(
        "Automated Testing", "other_technical", _word_pattern(r"pytest|junit|unit\s*testing")
    ),
    _SkillRule("Agile / Scrum", "other_technical", _word_pattern(r"agile|scrum")),
)


def extract_skills_from_text(text: str) -> dict[str, SkillCategory]:
    """Extract a deduplicated mapping of canonical skill -> category from text."""
    found: dict[str, SkillCategory] = {}
    if not text.strip():
        return found
    for rule in _SKILL_RULES:
        if rule.canonical not in found and rule.pattern.search(text):
            found[rule.canonical] = rule.category
    return found


def _confidence_for_sample(total_postings: int, extracted_postings: int) -> ConfidenceIndicator:
    if total_postings < 3 or extracted_postings == 0:
        return "insufficient"
    if total_postings < 10:
        return "low"
    if total_postings < 25:
        return "moderate"
    return "high"


def extract_skills(postings: list[JobPosting]) -> SkillAnalysisResult:
    """Extract and rank normalized technical skills across JobPosting records."""
    total = len(postings)
    if total == 0:
        return SkillAnalysisResult(
            total_postings=0,
            methodology=_METHODOLOGY,
            warnings=["No job postings provided; skill extraction could not be performed."],
            confidence_indicator="insufficient",
        )

    skill_counts: Counter[tuple[str, SkillCategory]] = Counter()
    postings_with_skills = 0
    postings_without_descriptions = 0

    for posting in postings:
        if not posting.description:
            postings_without_descriptions += 1
        combined_text = f"{posting.title}\n{posting.description or ''}"
        posting_skills = extract_skills_from_text(combined_text)
        if posting_skills:
            postings_with_skills += 1
        for skill_name, category in posting_skills.items():
            skill_counts[(skill_name, category)] += 1

    sorted_items = sorted(
        skill_counts.items(),
        key=lambda item: (-item[1], item[0][0].lower()),
    )

    ranked_skills: list[SkillDemandItem] = []
    by_category_map: dict[SkillCategory, list[SkillDemandItem]] = defaultdict(list)

    for idx, ((skill_name, category), count) in enumerate(sorted_items, start=1):
        demand_pct = round((count / total) * 100.0, 1)
        demand_item = SkillDemandItem(
            skill=skill_name,
            category=category,
            posting_count=count,
            demand_pct=demand_pct,
            rank=idx,
        )
        ranked_skills.append(demand_item)
        by_category_map[category].append(demand_item)

    category_summaries: list[CategorySkillSummary] = []
    for cat_key, cat_label in _CATEGORY_LABELS.items():
        cat_items = by_category_map.get(cat_key, [])
        if cat_items:
            category_summaries.append(
                CategorySkillSummary(
                    category=cat_key,
                    label=cat_label,
                    unique_skills_count=len(cat_items),
                    top_skills=cat_items[:10],
                )
            )

    warnings: list[str] = []
    if postings_without_descriptions > 0:
        warnings.append(
            f"{postings_without_descriptions} of {total} posting(s) lacked descriptions; "
            "skill extraction for those records relied on job titles only (Adzuna descriptions "
            "may also be truncated snippets)."
        )
    if postings_with_skills == 0:
        warnings.append("No recognized technical skills matched in retrieved titles/descriptions.")
    elif total < 10:
        warnings.append(
            f"Small posting sample ({total}); skill frequencies may shift with larger coverage."
        )

    return SkillAnalysisResult(
        total_postings=total,
        postings_with_extracted_skills=postings_with_skills,
        postings_without_descriptions=postings_without_descriptions,
        total_unique_skills=len(ranked_skills),
        top_skills=ranked_skills,
        by_category=category_summaries,
        methodology=_METHODOLOGY,
        warnings=warnings,
        confidence_indicator=_confidence_for_sample(total, postings_with_skills),
    )
