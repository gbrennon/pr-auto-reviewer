"""Primitive output data from a multi-phase review."""

from __future__ import annotations

from dataclasses import dataclass

from pr_auto_reviewer.application.dtos.primitive_json import JsonObject


@dataclass(frozen=True)
class RunMultiPhaseReviewResponse:
    """Represent a complete CodeReview without domain objects."""

    verdict: str
    reason: str
    summary: str
    items: tuple[JsonObject, ...]
    suggestions: tuple[JsonObject, ...]
    praise: tuple[JsonObject, ...]
    model_used: str
