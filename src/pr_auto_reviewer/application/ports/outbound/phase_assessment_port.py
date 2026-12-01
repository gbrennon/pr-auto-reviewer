"""Outbound port for assessing a completed review phase."""

from typing import Protocol

from pr_auto_reviewer.domain.value_objects.advisor_directive import AdvisorDirective
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.review_interaction_context import (
    ReviewInteractionContext,
)
from pr_auto_reviewer.domain.value_objects.review_phase import ReviewPhase


class PhaseAssessmentPort(Protocol):
    """Assess a phase through the domain-rich application boundary."""

    def assess(
        self,
        phase: ReviewPhase,
        assignment: str,
        phase_result: PhaseResult,
        interaction: ReviewInteractionContext,
    ) -> AdvisorDirective:
        """Return the advisor directive for the completed phase."""
        ...
