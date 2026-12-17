"""Cooperative timing decisions for daemon review execution."""

from __future__ import annotations

from dataclasses import dataclass

from pr_auto_reviewer.domain.value_objects.review_time_decision import (
    ReviewTimeDecision,
)


@dataclass(frozen=True)
class ReviewTimePolicy:
    """Apply strict poll and threshold boundaries to elapsed review time."""

    poll_interval_seconds: int
    threshold_seconds: int

    def __post_init__(self) -> None:
        """Require positive scheduling values."""
        if self.poll_interval_seconds <= 0:
            raise ValueError("Poll interval must be positive")
        if self.threshold_seconds <= 0:
            raise ValueError("Review threshold must be positive")

    @classmethod
    def from_poll_interval(cls, poll_interval_seconds: int) -> ReviewTimePolicy:
        """Derive the review threshold from the daemon poll interval."""
        if poll_interval_seconds <= 0:
            raise ValueError("Poll interval must be positive")
        return cls(
            poll_interval_seconds=poll_interval_seconds,
            threshold_seconds=2 * poll_interval_seconds,
        )

    def decide(
        self,
        elapsed_seconds: float,
        *,
        turn_completed: bool,
        current_cycle: int,
    ) -> ReviewTimeDecision:
        """Return strict overrun and pause decisions at a safe turn boundary."""
        cycle_overrun = elapsed_seconds > self.poll_interval_seconds
        should_pause = turn_completed and elapsed_seconds > self.threshold_seconds
        return ReviewTimeDecision(
            cycle_overrun=cycle_overrun,
            should_pause=should_pause,
            pause_reason=("review_threshold_exceeded" if should_pause else None),
            next_resume_cycle=(current_cycle + 1 if should_pause else None),
        )
