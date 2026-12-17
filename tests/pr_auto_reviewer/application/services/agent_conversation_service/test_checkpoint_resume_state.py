from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pr_auto_reviewer.application.dtos.agent_conversation_conversation_context import (
    ConversationContext,
)
from pr_auto_reviewer.application.dtos.agent_conversation_coverage_facts import (
    CoverageFacts,
)
from pr_auto_reviewer.application.dtos.agent_conversation_loop_state import (
    ConversationLoopState,
)
from pr_auto_reviewer.application.services.agent_conversation_coverage_tracker import (
    CoverageTracker,
)
from pr_auto_reviewer.application.services.conversation_runner import ConversationRunner
from pr_auto_reviewer.application.services.review_timing_controller import (
    ReviewTimingController,
)
from pr_auto_reviewer.domain.messages.commands.run_agent_conversation_command import (
    RunAgentConversationCommand,
)
from pr_auto_reviewer.domain.value_objects.conversation_guardrails import (
    ConversationGuardrails,
)
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.conversation_turn_state_machine import (
    ConversationTurnStateMachine,
)
from pr_auto_reviewer.domain.value_objects.phase_sequence_checkpoint import (
    PhaseSequenceCheckpoint,
)
from pr_auto_reviewer.domain.value_objects.review_execution_control import (
    ReviewExecutionControl,
)
from pr_auto_reviewer.domain.value_objects.turn_kind import TurnKind
from pr_auto_reviewer.domain.value_objects.turn_parse_result import TurnParseResult
from pr_auto_reviewer.infrastructure.persistence.review_checkpoint_codec import (
    ReviewCheckpointCodec,
)


class _FixedClock:
    def __init__(self, current: datetime) -> None:
        self._current = current

    def now(self) -> datetime:
        return self._current


def _command(control: ReviewExecutionControl) -> RunAgentConversationCommand:
    return RunAgentConversationCommand(
        system_prompt="Review the changes.",
        repo_path=Path("/repo"),
        changed_files=["src/app.py"],
        tool_execution=object(),
        review_session="session-1",
        phase_name="bug_hunt",
        phase_index=1,
        execution_control=control,
    )


def _state() -> ConversationLoopState:
    return ConversationLoopState(
        messages=[ConversationMessage(role="assistant", content="completed")],
        guardrails=ConversationGuardrails(max_turns=10, turn=4),
        coverage=CoverageFacts(readable_changed_files=("src/app.py",)),
        seen_tool_calls={
            ("read_file", '{"file": "src/app.py"}'),
        },
        read_file_results={},
        accumulated_praise=[],
        accumulated_suggestions=[],
        consecutive_blocks=3,
        verdict_nudged=True,
        coverage_autofill_attempted=True,
        run_snippet_count=2,
        repeated_tool_call_streak=4,
        read_file_replays={},
        last_verdict=TurnParseResult(
            kind=TurnKind.VERDICT,
            raw_items=[],
            metadata={
                "verdict": "approved",
                "reason": "clean",
                "summary": "done",
                "items": [],
                "suggestions": [],
                "praise": [],
            },
        ),
        turn_state=ConversationTurnStateMachine.initial(),
    )


def _expected_fields(state: ConversationLoopState) -> dict[str, object]:
    return {
        "consecutive_blocks": 3,
        "verdict_nudged": True,
        "coverage_autofill_attempted": True,
        "run_snippet_count": 2,
        "repeated_tool_call_streak": 4,
        "last_verdict": state.last_verdict,
    }


def _assert_fields(state: Any, expected: dict[str, object]) -> None:
    for field, value in expected.items():
        assert getattr(state, field) == value


def test_checkpoint_snapshot_and_resume_preserves_mutable_conversation_state() -> None:
    control = ReviewExecutionControl(
        repository="owner/repo",
        pr_number=42,
        head_sha="abc123",
        review_start_time="2026-12-16T00:00:00+00:00",
        poll_interval_seconds=10,
        threshold_seconds=20,
        current_cycle=4,
    )
    command = _command(control)
    state = _state()
    sequence = PhaseSequenceCheckpoint(
        phase_name="bug_hunt",
        phase_index=1,
        completed_turn=state.guardrails.turn,
        completed_phase_results=(),
        completed_findings=(),
        next_phase_brief=None,
        accumulated_praise=(),
        accumulated_suggestions=(),
    )

    checkpoint = ReviewTimingController(
        _FixedClock(datetime(2026, 12, 16, 0, 0, 21, tzinfo=UTC))
    ).after_completed_turn(command, state, sequence)

    assert checkpoint is not None
    conversation = checkpoint.current_turn_state
    assert conversation is not None
    expected = _expected_fields(state)
    _assert_fields(conversation, expected)

    context = ConversationContext(
        command=command,
        coverage=state.coverage,
        initial_guardrails=state.guardrails,
    )
    runner = ConversationRunner.__new__(ConversationRunner)
    runner._coverage_tracker = CoverageTracker()

    resumed, _ = runner._resumed_state(context, checkpoint)

    _assert_fields(resumed, expected)


def test_checkpoint_codec_round_trips_mutable_conversation_state() -> None:
    control = ReviewExecutionControl(
        repository="owner/repo",
        pr_number=42,
        head_sha="abc123",
        review_start_time="2026-12-16T00:00:00+00:00",
        poll_interval_seconds=10,
        threshold_seconds=20,
        current_cycle=4,
    )
    command = _command(control)
    state = _state()
    sequence = PhaseSequenceCheckpoint(
        phase_name="bug_hunt",
        phase_index=1,
        completed_turn=state.guardrails.turn,
        completed_phase_results=(),
        completed_findings=(),
        next_phase_brief=None,
        accumulated_praise=(),
        accumulated_suggestions=(),
    )
    checkpoint = ReviewTimingController(
        _FixedClock(datetime(2026, 12, 16, 0, 0, 21, tzinfo=UTC))
    ).after_completed_turn(command, state, sequence)

    assert checkpoint is not None
    restored = ReviewCheckpointCodec.decode(ReviewCheckpointCodec.encode(checkpoint))

    assert restored is not None
    assert restored.current_turn_state is not None
    _assert_fields(restored.current_turn_state, _expected_fields(state))
