"""ReviewPhaseStartedEvent — emitted before a review phase calls the model."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ReviewPhaseStartedEvent:
    """Describe the effective runtime budget and identity of a phase."""

    phase_name: str
    phase_index: int
    total_phases: int
    subagent_role: str
    max_turns: int
