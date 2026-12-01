"""Primitive output data for a completed phase assessment."""

from dataclasses import dataclass


@dataclass(frozen=True)
class AssessPhaseResponse:
    """Return an advisor directive without exposing domain value objects."""

    grade: str
    feedback: str
    improved_prompt: str
