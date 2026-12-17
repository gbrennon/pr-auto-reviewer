from dataclasses import FrozenInstanceError

import pytest

from pr_auto_reviewer.domain.value_objects.review_checkpoint import ReviewCheckpoint
from pr_auto_reviewer.domain.value_objects.review_execution_control import (
    ReviewExecutionControl,
)


def test_review_execution_control_carries_checkpoint_and_is_frozen() -> None:
    checkpoint = ReviewCheckpoint(
        schema_version=1,
        repository="owner/repo",
        pr_number=42,
        head_sha="abc123",
        review_session="session-1",
        review_start_time="2026-12-16T00:00:00+00:00",
        active_elapsed_seconds=20.5,
        current_attempt=1,
        feedback_round=0,
        phase_name="bug_hunt",
        phase_index=0,
        completed_turn=2,
        conversation_messages=(),
        guardrail_counters=(),
        seen_tool_keys=(),
        replayed_tool_keys=(),
        accumulated_praise=(),
        accumulated_suggestions=(),
        current_turn_state=None,
        completed_phase_results=(),
        completed_findings=(),
        next_phase_brief=None,
        next_resume_cycle=5,
    )
    control = ReviewExecutionControl(
        repository="owner/repo",
        pr_number=42,
        head_sha="abc123",
        review_start_time="2026-12-16T00:00:00+00:00",
        poll_interval_seconds=10,
        threshold_seconds=20,
        current_cycle=4,
        checkpoint=checkpoint,
        segment_start_time="2026-12-16T00:01:00+00:00",
        prior_active_elapsed_seconds=20.5,
    )

    assert control.checkpoint is checkpoint
    assert control.current_cycle == 4
    assert control.segment_start_time == "2026-12-16T00:01:00+00:00"
    assert control.prior_active_elapsed_seconds == 20.5
    with pytest.raises(FrozenInstanceError):
        setattr(control, "current_cycle" + "", 5)
