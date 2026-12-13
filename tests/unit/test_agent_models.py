"""Unit tests for clarification, search plan, and execution result Pydantic models."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.models import (
    AgentExecutionResult,
    ClarificationAssessment,
    ClarificationQuestion,
    SearchPlan,
)


def test_clarification_assessment_enforces_max_three_questions() -> None:
    """ClarificationAssessment must reject more than three questions per round."""
    questions = [
        ClarificationQuestion(
            question=f"Clarification question {idx}?",
            reason="Specificity required.",
            field_name="job_title",
        )
        for idx in range(4)
    ]

    with pytest.raises(ValidationError):
        ClarificationAssessment(
            is_clear=False,
            questions=questions,
            reasoning="Multiple fields require refinement.",
        )


def test_clarification_question_normalizes_options() -> None:
    """Choice options should be whitespace-trimmed and empty items dropped."""
    q = ClarificationQuestion(
        question="Which role should we target?",
        reason="Umbrella role title.",
        field_name="job_title",
        answer_type="choice",
        options=[" Data Engineer ", "", "Data Scientist "],
    )
    assert q.options == ["Data Engineer", "Data Scientist"]


def test_search_plan_deduplicates_lists_and_preserves_order() -> None:
    """SearchPlan must clean and deduplicate alternative titles, locations, and keywords."""
    plan = SearchPlan(
        primary_job_title="Python Developer",
        alternative_job_titles=["Python Engineer", "python engineer", " Backend Developer "],
        locations=["Bangalore", "bangalore", "Karnataka"],
        search_keywords=["Python", "Developer", "python"],
        seniority="Senior",
        work_mode="Hybrid",
        currency="INR",
        search_rationale="Target Python Developer supply across Bangalore.",
    )

    assert plan.alternative_job_titles == ["Python Engineer", "Backend Developer"]
    assert plan.locations == ["Bangalore", "Karnataka"]
    assert plan.search_keywords == ["Python", "Developer"]
    assert plan.seniority == "Senior"
    assert plan.work_mode == "Hybrid"
    assert plan.currency == "INR"


def test_agent_execution_result_defaults() -> None:
    """AgentExecutionResult should initialize safely with typed defaults."""
    result = AgentExecutionResult(thread_id="tms-123", status="completed")
    assert result.warnings == []
    assert result.errors == []
    assert result.user_answers == {}
    assert result.clarification_round == 0
