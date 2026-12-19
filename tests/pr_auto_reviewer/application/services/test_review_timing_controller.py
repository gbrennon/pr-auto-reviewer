from dataclasses import replace
from datetime import UTC, datetime

import pytest

from pr_auto_reviewer.application.services.review_timing_controller import (
    ReviewTimingController,
)
from pr_auto_reviewer.domain.value_objects.review_execution_control import (
    ReviewExecutionControl,
)
from pr_auto_reviewer.domain.value_objects.review_time_policy import ReviewTimePolicy


class FakeClock:
    def __init__(self, value: float) -> None:
        self.value = value

    def now(self) -> float:
        return self.value


def control(threshold_seconds: int = 600) -> ReviewExecutionControl:
    return ReviewExecutionControl(
        checkpoint_id="checkpoint-1",
        repository="owner/repo",
        pr_number=1,
        head_sha="sha",
        review_session="session-1",
        review_start_time=0.0,
        active_elapsed_seconds=10.0,
        segment_start_time=100.0,
        threshold_seconds=threshold_seconds,
        next_resume_cycle=2,
    )


def test_after_completed_turn_uses_control_threshold() -> None:
    timing = ReviewTimingController(FakeClock(701.0), ReviewTimePolicy(60, 600))

    assert timing.after_completed_turn(control()) is True


def test_after_completed_turn_accepts_datetime_clock_values() -> None:
    clock = FakeClock(datetime.fromtimestamp(701.0, UTC))
    timing = ReviewTimingController(clock, ReviewTimePolicy(60, 600))

    assert timing.after_completed_turn(control()) is True


def test_after_completed_turn_keeps_strict_boundary() -> None:
    timing = ReviewTimingController(FakeClock(690.0), ReviewTimePolicy(60, 600))

    assert timing.after_completed_turn(control()) is False
    assert timing.after_completed_turn(replace(control(), threshold_seconds=10)) is True


def test_resume_uses_new_segment_budget_after_cumulative_pause() -> None:
    timing = ReviewTimingController(FakeClock(101.0), ReviewTimePolicy(60, 600))
    resumed = replace(control(), active_elapsed_seconds=1200.0)

    assert timing.after_completed_turn(resumed) is False


def test_after_completed_turn_without_control_does_not_pause() -> None:
    timing = ReviewTimingController(FakeClock(1000.0), ReviewTimePolicy(60, 600))

    assert timing.after_completed_turn(None) is False


def test_review_time_policy_rejects_invalid_values() -> None:
    with pytest.raises(ValueError):
        ReviewTimePolicy(0, 600)
    with pytest.raises(ValueError):
        ReviewTimePolicy(60, 0)
