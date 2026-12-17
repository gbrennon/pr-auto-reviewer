"""Decision returned by cooperative review timing policy."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ReviewTimeDecision:
    """Describe whether a completed turn crossed timing boundaries."""

    cycle_overrun: bool
    should_pause: bool
    pause_reason: str | None = None
    next_resume_cycle: int | None = None
