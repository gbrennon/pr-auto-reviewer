from dataclasses import FrozenInstanceError

import pytest

from pr_auto_reviewer.domain.value_objects.phase_sequence_checkpoint import (
    PhaseSequenceCheckpoint,
)


def test_phase_sequence_checkpoint_preserves_nested_tuples_and_is_frozen() -> None:
    checkpoint = PhaseSequenceCheckpoint(
        phase_name="bug_hunt",
        phase_index=1,
        completed_turn=3,
        completed_phase_results=("phase",),
        completed_findings=("finding",),
        next_phase_brief="Continue.",
        accumulated_praise=("praise",),
        accumulated_suggestions=("suggestion",),
    )

    assert checkpoint.completed_phase_results == ("phase",)
    assert checkpoint.completed_findings == ("finding",)
    assert isinstance(checkpoint.accumulated_suggestions, tuple)
    with pytest.raises(FrozenInstanceError):
        setattr(checkpoint, "phase_name" + "", "other")
