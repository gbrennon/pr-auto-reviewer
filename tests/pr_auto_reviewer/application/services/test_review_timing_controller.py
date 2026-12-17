from datetime import UTC, datetime
from pathlib import Path

from pr_auto_reviewer.application.dtos.agent_conversation_coverage_facts import (
    CoverageFacts,
)
from pr_auto_reviewer.application.dtos.agent_conversation_loop_state import (
    ConversationLoopState,
)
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


class FakeClock:
    def __init__(self, current: datetime) -> None:
        self.current = current

    def now(self) -> datetime:
        return self.current


class TestReviewTimingController:
    def _command(self) -> RunAgentConversationCommand:
        return RunAgentConversationCommand(
            system_prompt="review",
            repo_path=Path("/repo"),
            changed_files=["src/app.py"],
            tool_execution=object(),
            review_session="session-1",
            execution_control=ReviewExecutionControl(
                repository="owner/repo",
                pr_number=42,
                head_sha="abc123",
                review_start_time="2026-12-16T00:00:00+00:00",
                poll_interval_seconds=10,
                threshold_seconds=20,
                current_cycle=4,
            ),
        )

    def _state(self) -> ConversationLoopState:
        return ConversationLoopState(
            messages=[ConversationMessage(role="assistant", content="done")],
            guardrails=ConversationGuardrails(turn=4),
            coverage=CoverageFacts(readable_changed_files=("src/app.py",)),
            seen_tool_calls={("read_file", "src/app.py")},
            read_file_results={},
            accumulated_praise=[],
            accumulated_suggestions=[],
            consecutive_blocks=0,
            verdict_nudged=False,
            coverage_autofill_attempted=False,
            run_snippet_count=0,
            repeated_tool_call_streak=0,
            read_file_replays={},
            last_verdict=None,
            turn_state=ConversationTurnStateMachine.initial(),
        )

    def _sequence_checkpoint(self) -> PhaseSequenceCheckpoint:
        return PhaseSequenceCheckpoint(
            phase_name="bug_hunt",
            phase_index=1,
            completed_turn=4,
            completed_phase_results=(),
            completed_findings=(),
            next_phase_brief="continue",
            accumulated_praise=(),
            accumulated_suggestions=(),
        )

    def test_exact_threshold_does_not_pause(self) -> None:
        clock = FakeClock(datetime(2026, 12, 16, 0, 0, 20, tzinfo=UTC))
        controller = ReviewTimingController(clock)

        checkpoint = controller.after_completed_turn(
            self._command(), self._state(), self._sequence_checkpoint()
        )

        assert checkpoint is None

    def test_pause_snapshots_completed_turn_after_threshold(self) -> None:
        clock = FakeClock(datetime(2026, 12, 16, 0, 0, 21, tzinfo=UTC))
        controller = ReviewTimingController(clock)

        checkpoint = controller.after_completed_turn(
            self._command(), self._state(), self._sequence_checkpoint()
        )

        assert checkpoint is not None
        assert checkpoint.completed_turn == 4
        assert checkpoint.conversation_messages[0].content == "done"
        assert checkpoint.next_resume_cycle == 5

    def test_missing_control_never_reads_clock(self) -> None:
        command = self._command()
        command = RunAgentConversationCommand(
            system_prompt=command.system_prompt,
            repo_path=command.repo_path,
            changed_files=command.changed_files,
            tool_execution=command.tool_execution,
            review_session=command.review_session,
        )
        clock = FakeClock(datetime.now(UTC))
        controller = ReviewTimingController(clock)

        assert controller.after_completed_turn(
            command, self._state(), self._sequence_checkpoint()
        ) is None
