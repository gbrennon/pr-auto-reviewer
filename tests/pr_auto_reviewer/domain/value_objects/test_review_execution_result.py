"""Tests for paused review execution result invariants."""

from dataclasses import FrozenInstanceError

import pytest

from pr_auto_reviewer.domain.value_objects.review_execution_result import (
    ReviewExecutionResult,
)
from pr_auto_reviewer.domain.value_objects.review_pause_outcome import (
    ReviewPauseOutcome,
)


class TestReviewExecutionResult:
    """ReviewExecutionResult permits only valid completed or paused states."""

    @staticmethod
    def _pause() -> ReviewPauseOutcome:
        return ReviewPauseOutcome(
            repository="owner/repo",
            pr_number=42,
            head_sha="abc123",
            review_start_time="2026-12-16T00:00:00+00:00",
            elapsed_seconds=20.5,
            poll_interval_seconds=10,
            threshold_seconds=20,
            pause_reason="review_threshold_exceeded",
            phase_name="bug_hunt",
            phase_index=1,
            completed_turn=4,
            checkpoint_id="checkpoint-1",
            checkpoint_state="saved",
            next_resume_cycle=5,
        )

    def test_pause_result_requires_pause_and_duration(self) -> None:
        result = ReviewExecutionResult(
            reviewed=False, duration_seconds=20.5, pause=self._pause()
        )

        assert result.pause == self._pause()

    def test_unreviewed_result_without_pause_cannot_have_duration(self) -> None:
        with pytest.raises(ValueError, match="pause"):
            ReviewExecutionResult(reviewed=False, duration_seconds=1.0)

    def test_paused_result_requires_pause_outcome(self) -> None:
        with pytest.raises(ValueError, match="pause"):
            ReviewExecutionResult(reviewed=False, duration_seconds=20.5, pause=None)

    def test_completed_result_cannot_have_pause(self) -> None:
        with pytest.raises(ValueError, match="pause"):
            ReviewExecutionResult(
                reviewed=True, duration_seconds=1.0, pause=self._pause()
            )

    def test_pause_aliases_and_result_are_frozen(self) -> None:
        pause = self._pause()
        result = ReviewExecutionResult(
            reviewed=False,
            duration_seconds=pause.elapsed_seconds,
            pause=pause,
        )

        assert pause.elapsed_duration == pause.elapsed_seconds
        assert pause.checkpoint_identifier == pause.checkpoint_id
        assert pause.next_eligible_cycle == pause.next_resume_cycle
        with pytest.raises(FrozenInstanceError):
            setattr(result, "review" + "ed", True)
