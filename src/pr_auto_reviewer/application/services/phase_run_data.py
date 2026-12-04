"""Immutable data produced by one phase sequence."""

from __future__ import annotations

from dataclasses import dataclass

from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult


@dataclass(frozen=True)
class PhaseRunData:
    """Accumulated validated candidates and phase metadata."""

    items: tuple[ReviewFinding, ...]
    phase_results: tuple[tuple[str, PhaseResult], ...]
    last_phase_result: PhaseResult | None
    suggestions_phase_result: PhaseResult | None

    def result_for(self, phase_id: str) -> PhaseResult | None:
        """Return the result for a phase identifier, if present."""
        return dict(self.phase_results).get(phase_id)
