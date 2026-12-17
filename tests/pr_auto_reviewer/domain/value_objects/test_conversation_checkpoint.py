from dataclasses import FrozenInstanceError

import pytest

from pr_auto_reviewer.domain.value_objects.conversation_checkpoint import (
    ConversationCheckpoint,
)


def test_conversation_checkpoint_preserves_nested_tuples_and_is_frozen() -> None:
    checkpoint = ConversationCheckpoint(
        messages=("message",),
        guardrail_counters=(("empty", 1),),
        seen_tool_keys=("read_file:path",),
        replayed_tool_keys=("read_file:path",),
        current_turn_state={"state": "complete"},
    )

    assert checkpoint.messages == ("message",)
    assert checkpoint.guardrail_counters == (("empty", 1),)
    assert isinstance(checkpoint.messages, tuple)
    assert isinstance(checkpoint.guardrail_counters, tuple)
    with pytest.raises(FrozenInstanceError):
        setattr(checkpoint, "messages" + "", ())
