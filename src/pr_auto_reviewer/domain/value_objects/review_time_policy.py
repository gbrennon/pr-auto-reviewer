"""Explicit active-review duration policy."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ReviewTimePolicy:
    """Define polling cadence and the independent active-review boundary."""

    poll_interval_seconds: int
    threshold_seconds: int

    def __post_init__(self) -> None:
        """Require positive scheduling and duration values."""
        if self.poll_interval_seconds <= 0:
            raise ValueError("poll_interval_seconds must be positive")
        if self.threshold_seconds <= 0:
            raise ValueError("threshold_seconds must be positive")

    @classmethod
    def from_poll_interval(cls, poll_interval_seconds: int) -> ReviewTimePolicy:
        """Build the historical policy using a ten-minute duration default."""
        return cls(poll_interval_seconds, 600)

    def exceeded(self, elapsed_seconds: float) -> bool:
        """Return whether elapsed active time is strictly beyond the boundary."""
        return elapsed_seconds > self.threshold_seconds
