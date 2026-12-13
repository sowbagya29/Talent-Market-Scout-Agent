"""Pydantic models for clarification assessment and human-in-the-loop payloads."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.models.hiring_request import HiringRequestDraft

AnswerType = Literal["text", "choice"]


class ClarificationQuestion(BaseModel):
    """A single targeted clarification question for an ambiguous hiring request."""

    question: str = Field(..., min_length=3, max_length=300)
    reason: str = Field(..., min_length=3, max_length=300)
    field_name: str = Field(..., min_length=2, max_length=60)
    answer_type: AnswerType = Field(default="text")
    options: list[str] | None = Field(default=None)

    @field_validator("question", "reason", "field_name", mode="before")
    @classmethod
    def _strip_required_strings(cls, value: str) -> str:
        cleaned = str(value).strip() if value is not None else ""
        if not cleaned:
            raise ValueError("Field cannot be empty.")
        return cleaned

    @field_validator("options", mode="before")
    @classmethod
    def _normalize_options(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        cleaned = [str(item).strip() for item in value if str(item).strip()]
        return cleaned or None


class ClarificationAssessment(BaseModel):
    """Structured assessment determining whether a hiring request is sufficiently clear."""

    is_clear: bool
    questions: list[ClarificationQuestion] = Field(default_factory=list, max_length=3)
    reasoning: str = Field(..., min_length=3, max_length=600)

    @field_validator("reasoning", mode="before")
    @classmethod
    def _strip_reasoning(cls, value: str) -> str:
        cleaned = str(value).strip() if value is not None else ""
        if not cleaned:
            raise ValueError("Reasoning cannot be empty.")
        return cleaned


class ClarificationInterruptPayload(BaseModel):
    """Serializable payload surfaced to callers when the graph pauses for clarification."""

    original_request: HiringRequestDraft
    current_request: HiringRequestDraft
    round_number: int = Field(..., ge=1)
    max_rounds: int = Field(..., ge=1)
    reasoning: str
    questions: list[ClarificationQuestion] = Field(default_factory=list, max_length=3)
