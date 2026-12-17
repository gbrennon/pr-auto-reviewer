from dataclasses import FrozenInstanceError

import pytest

from pr_auto_reviewer.domain.value_objects.review_checkpoint import ReviewCheckpoint


def test_review_checkpoint_preserves_nested_tuples_and_is_frozen() -> None:
    checkpoint = ReviewCheckpoint(
        schema_version=1,
        repository="owner/repo",
        pr_number=42,
        head_sha="abc123",
        review_session="session-1",
        review_start_time="2026-12-16T00:00:00+00:00",
        active_elapsed_seconds=20.5,
        current_attempt=1,
        feedback_round=2,
        phase_name="bug_hunt",
        phase_index=1,
        completed_turn=4,
        conversation_messages=("message",),
        guardrail_counters=(("empty", 1),),
        seen_tool_keys=("read_file:path",),
        replayed_tool_keys=(),
        accumulated_praise=("praise",),
        accumulated_suggestions=("suggestion",),
        current_turn_state=None,
        completed_phase_results=("phase",),
        completed_findings=("finding",),
        next_phase_brief=None,
        next_resume_cycle=5,
    )

    assert checkpoint.conversation_messages == ("message",)
    assert checkpoint.guardrail_counters == (("empty", 1),)
    assert isinstance(checkpoint.completed_findings, tuple)
    with pytest.raises(FrozenInstanceError):
        setattr(checkpoint, "head_sha" + "", "different")
