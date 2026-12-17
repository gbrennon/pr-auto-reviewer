"""Tests for primitive response state invariants."""

from pr_auto_reviewer.application.dtos.responses.review_pull_request_response import (
    ReviewPullRequestResponse,
)
from pr_auto_reviewer.domain.value_objects.review_pause_outcome import (
    ReviewPauseOutcome,
)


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


def test_completed_skipped_and_paused_responses_preserve_state() -> None:
    completed = ReviewPullRequestResponse(reviewed=True, duration_seconds=1.0)
    skipped = ReviewPullRequestResponse(reviewed=False, duration_seconds=None)
    pause = _pause()
    paused = ReviewPullRequestResponse(
        reviewed=False,
        duration_seconds=pause.elapsed_seconds,
        pause=pause,
    )

    assert completed.reviewed is True
    assert skipped.reviewed is False
    assert skipped.duration_seconds is None
    assert paused.reviewed is False
    assert paused.pause is pause
    assert paused.duration_seconds == pause.elapsed_seconds
