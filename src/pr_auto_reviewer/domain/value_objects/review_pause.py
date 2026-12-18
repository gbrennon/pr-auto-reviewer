"""Metadata returned when a review pauses at its active-time boundary."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ReviewPause:
    """Describe the checkpoint retained for a paused review."""

    checkpoint_id: str
    phase_name: str
    completed_turn: int
    elapsed_seconds: float
    next_resume_cycle: int
