"""Unit tests for conditional routing and LLM/deterministic clarity assessment."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from app.agent import llm as llm_module
from app.agent.routing import (
    route_after_clarification,
    route_after_clarity,
    route_after_intake,
)
from app.agent.state import AgentState
from app.config import Settings
from app.models import ClarificationAssessment, ClarificationQuestion, HiringRequestDraft


@pytest.mark.parametrize(
    ("job_title", "location", "expected_clear"),
    [
        ("Python Developer", "Bangalore", True),
        ("Senior Java Backend Developer", "Hyderabad", True),
        ("Engineer", "Texas", False),
        ("Developer", "India", False),
        ("Data Professional", "Bangalore", False),
    ],
)
def test_deterministic_clarity_assessment_examples(
    job_title: str,
    location: str,
    expected_clear: bool,
) -> None:
    """Deterministic clarity assessment should separate specific vs ambiguous requests."""
    draft = HiringRequestDraft(job_title=job_title, location=location)
    assessment = llm_module.assess_clarity_deterministic(draft)

    assert assessment.is_clear is expected_clear
    assert len(assessment.questions) <= 3
    if expected_clear:
        assert assessment.questions == []
    else:
        assert len(assessment.questions) >= 1


def test_remote_country_location_is_accepted_when_role_is_specific() -> None:
    """A specific role with Remote work mode should not fail on country-level location."""
    draft = HiringRequestDraft(
        job_title="Python Developer",
        location="India",
        work_mode="Remote",
    )
    assessment = llm_module.assess_clarity_deterministic(draft)
    assert assessment.is_clear is True


def test_evaluate_clarity_uses_fallback_without_api_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Missing OpenAI key must trigger deterministic fallback without network calls."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    settings = Settings(_env_file=None)
    draft = HiringRequestDraft(job_title="Engineer", location="Texas")

    assessment, mode, warning = llm_module.evaluate_request_clarity(draft, settings=settings)

    assert mode == "deterministic_fallback"
    assert warning is None
    assert assessment.is_clear is False


def test_evaluate_clarity_with_mocked_openai_structured_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Configured OpenAI key should use ChatOpenAI structured output when available."""
    settings = Settings(_env_file=None, OPENAI_API_KEY="sk-mock-secret-key")
    expected = ClarificationAssessment(
        is_clear=False,
        questions=[
            ClarificationQuestion(
                question="Which engineering specialization is needed?",
                reason="Role title is too broad.",
                field_name="job_title",
            )
        ],
        reasoning="LLM assessment identified missing specialization.",
    )

    mock_structured = MagicMock()
    mock_structured.invoke.return_value = expected
    mock_chat_instance = MagicMock()
    mock_chat_instance.with_structured_output.return_value = mock_structured
    mock_chat_cls = MagicMock(return_value=mock_chat_instance)
    monkeypatch.setattr(llm_module, "ChatOpenAI", mock_chat_cls)

    draft = HiringRequestDraft(job_title="Engineer", location="Austin, TX")
    assessment, mode, warning = llm_module.evaluate_request_clarity(draft, settings=settings)

    assert mode == "openai"
    assert warning is None
    assert assessment == expected
    mock_chat_cls.assert_called_once()


def test_evaluate_clarity_handles_openai_error_gracefully_without_leaking_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """OpenAI runtime failures must fall back safely without exposing API keys."""
    secret = "sk-do-not-expose-this-key"
    settings = Settings(_env_file=None, OPENAI_API_KEY=secret)

    mock_structured = MagicMock()
    mock_structured.invoke.side_effect = RuntimeError(f"Simulated error with {secret}")
    mock_chat_instance = MagicMock()
    mock_chat_instance.with_structured_output.return_value = mock_structured
    monkeypatch.setattr(llm_module, "ChatOpenAI", MagicMock(return_value=mock_chat_instance))

    draft = HiringRequestDraft(job_title="Python Developer", location="Bangalore")
    assessment, mode, warning = llm_module.evaluate_request_clarity(draft, settings=settings)

    assert mode == "deterministic_fallback"
    assert assessment.is_clear is True
    assert warning is not None
    assert "deterministic assessment fallback" in warning
    assert secret not in warning


def test_routing_functions_enforce_bounds_and_error_exits() -> None:
    """Routing functions transition cleanly on clear, ambiguous, max-round, and error states."""
    base_req = HiringRequestDraft(job_title="Engineer", location="Texas")

    assert route_after_intake({"original_request": base_req}) == "assess_request_clarity"
    assert route_after_intake({"original_request": base_req, "errors": ["bad"]}) == "end"

    assert (
        route_after_clarity(
            AgentState(
                original_request=base_req,
                is_request_clear=True,
                clarification_round=0,
                max_clarification_rounds=2,
            )
        )
        == "plan_search"
    )
    assert (
        route_after_clarity(
            AgentState(
                original_request=base_req,
                is_request_clear=False,
                clarification_round=0,
                max_clarification_rounds=2,
            )
        )
        == "clarify_request"
    )
    assert (
        route_after_clarity(
            AgentState(
                original_request=base_req,
                is_request_clear=False,
                clarification_round=2,
                max_clarification_rounds=2,
            )
        )
        == "plan_search"
    )

    assert route_after_clarification({"original_request": base_req}) == "assess_request_clarity"
    assert (
        route_after_clarification(
            {"original_request": base_req, "execution_status": "failed", "errors": ["bad resume"]}
        )
        == "end"
    )
