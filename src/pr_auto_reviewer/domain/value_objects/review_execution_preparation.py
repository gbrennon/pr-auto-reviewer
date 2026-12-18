"""Preparation result for resumable review execution."""

from __future__ import annotations

from dataclasses import dataclass

from .review_execution_control import ReviewExecutionControl


@dataclass(frozen=True)
class ReviewExecutionPreparation:
    """Describe whether a review may start and its optional control state."""

    control: ReviewExecutionControl | None
    should_skip: bool
