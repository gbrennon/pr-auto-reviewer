"""Value object carrying the inputs for one phase prompt."""

from __future__ import annotations

from dataclasses import dataclass

from pr_auto_reviewer.domain.value_objects.review_phase import ReviewPhase
from pr_auto_reviewer.domain.value_objects.review_plan import ReviewPlan


@dataclass(frozen=True)
class PhasePromptRequest:
    """Inputs needed to render and ground a phase prompt."""

    plan: ReviewPlan
    phase: ReviewPhase
    assignment: str
    feedback: str
    previous_findings: str
