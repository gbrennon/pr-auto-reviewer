"""Tests for cooperative review timing decisions."""

import pytest

from pr_auto_reviewer.domain.value_objects.review_time_policy import (
    ReviewTimePolicy,
)


class TestReviewTimePolicy:
    """ReviewTimePolicy preserves exact scheduling boundaries."""

    def test_from_poll_interval_derives_double_threshold(self) -> None:
        policy = ReviewTimePolicy.from_poll_interval(10)

        assert policy.poll_interval_seconds == 10
        assert policy.threshold_seconds == 20

    @pytest.mark.parametrize(
        ("elapsed", "expected_overrun"),
        [(9.9, False), (10.0, False), (10.1, True)],
    )
    def test_cycle_overrun_uses_strict_interval_boundary(
        self, elapsed: float, expected_overrun: bool
    ) -> None:
        decision = ReviewTimePolicy.from_poll_interval(10).decide(
            elapsed, turn_completed=True, current_cycle=4
        )

        assert decision.cycle_overrun is expected_overrun

    @pytest.mark.parametrize(
        ("elapsed", "expected_pause"),
        [(20.0, False), (20.1, True)],
    )
    def test_pause_uses_strict_threshold_boundary(
        self, elapsed: float, expected_pause: bool
    ) -> None:
        decision = ReviewTimePolicy.from_poll_interval(10).decide(
            elapsed, turn_completed=True, current_cycle=4
        )

        assert decision.should_pause is expected_pause
        assert decision.pause_reason == (
            "review_threshold_exceeded" if expected_pause else None
        )
        assert decision.next_resume_cycle == (5 if expected_pause else None)

    def test_pause_requires_completed_turn(self) -> None:
        decision = ReviewTimePolicy.from_poll_interval(10).decide(
            21.0, turn_completed=False, current_cycle=4
        )

        assert decision.should_pause is False
        assert decision.pause_reason is None
        assert decision.next_resume_cycle is None

    @pytest.mark.parametrize("interval", [0, -1])
    def test_from_poll_interval_rejects_non_positive_interval(
        self, interval: int
    ) -> None:
        with pytest.raises(ValueError, match="positive"):
            ReviewTimePolicy.from_poll_interval(interval)
