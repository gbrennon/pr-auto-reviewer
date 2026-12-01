"""Outbound port for briefing the next review phase."""

from typing import Protocol

from pr_auto_reviewer.domain.value_objects.review_interaction_context import (
    ReviewInteractionContext,
)
from pr_auto_reviewer.domain.value_objects.review_phase import ReviewPhase


class NextPhaseBriefingPort(Protocol):
    """Produce a focused assignment from domain phase evidence."""

    def brief(
        self,
        phase: ReviewPhase,
        findings_summary: str,
        interaction: ReviewInteractionContext,
    ) -> str:
        """Return the manager's assignment for the phase."""
        ...
