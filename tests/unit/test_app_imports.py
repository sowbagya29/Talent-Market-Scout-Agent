"""Unit tests verifying safe imports and preliminary draft model behavior."""

from __future__ import annotations

import importlib

import pytest
from pydantic import ValidationError

from app.models.hiring_request import HiringRequestDraft


@pytest.mark.parametrize(
    "module_name",
    [
        "app",
        "app.config",
        "app.main",
        "app.agent",
        "app.agent.graph",
        "app.agent.llm",
        "app.agent.nodes",
        "app.agent.routing",
        "app.agent.runner",
        "app.agent.state",
        "app.tools",
        "app.models",
        "app.models.agent_result",
        "app.models.clarification",
        "app.models.hiring_request",
        "app.models.job_posting",
        "app.models.market_analysis",
        "app.models.market_report",
        "app.models.research_record",
        "app.models.search_plan",
        "app.services",
        "app.services.adzuna_client",
        "app.services.deduplication",
        "app.services.demand_analysis",
        "app.services.job_search",
        "app.services.market_analysis",
        "app.services.persistence",
        "app.services.report_generator",
        "app.services.salary_analysis",
        "app.services.skill_extraction",
        "app.ui",
        "app.ui.components",
        "app.ui.pages",
    ],
)
def test_package_imports_succeed_without_api_keys(
    monkeypatch: pytest.MonkeyPatch,
    module_name: str,
) -> None:
    """All foundation modules must import cleanly when credentials are unset."""
    for key in ("OPENAI_API_KEY", "ADZUNA_APP_ID", "ADZUNA_APP_KEY"):
        monkeypatch.delenv(key, raising=False)

    module = importlib.import_module(module_name)
    assert module is not None


def test_hiring_request_draft_normalization() -> None:
    """Optional 'Unspecified' choices normalize to None and required fields trim whitespace."""
    draft = HiringRequestDraft(
        job_title="  Staff Data Engineer  ",
        location="  Bengaluru, India  ",
        seniority="Unspecified",
        work_mode="Hybrid",
        currency="INR",
    )

    assert draft.job_title == "Staff Data Engineer"
    assert draft.location == "Bengaluru, India"
    assert draft.seniority is None
    assert draft.work_mode == "Hybrid"
    assert draft.currency == "INR"


def test_hiring_request_draft_requires_title_and_location() -> None:
    """Blank required fields must fail validation."""
    with pytest.raises(ValidationError):
        HiringRequestDraft(job_title="   ", location="Mumbai")
