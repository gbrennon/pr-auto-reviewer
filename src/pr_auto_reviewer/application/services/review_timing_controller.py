"""Decide whether one review segment must pause after a model turn."""

from __future__ import annotations

from datetime import datetime

from pr_auto_reviewer.application.ports.outbound.clock_port import ClockPort
from pr_auto_reviewer.domain.value_objects.review_execution_control import (
    ReviewExecutionControl,
)
from pr_auto_reviewer.domain.value_objects.review_time_policy import ReviewTimePolicy


class ReviewTimingController:
    """Apply an execution control's per-segment active-time threshold."""

    def __init__(self, clock: ClockPort, review_time_policy: ReviewTimePolicy) -> None:
        self._clock = clock
        self._review_time_policy = review_time_policy

    def after_completed_turn(
        self,
        control: ReviewExecutionControl | None,
        elapsed_seconds: float | None = None,
    ) -> bool:
        """Return whether the completed turn crossed the segment boundary."""
        if control is None:
            return False
        elapsed = elapsed_seconds
        if elapsed is None:
            now = self._clock.now()
            now_seconds = (
                now.timestamp() if isinstance(now, datetime) else float(now)
            )
            elapsed = max(0.0, now_seconds - control.segment_start_time)
        threshold = control.threshold_seconds
        return elapsed > threshold
