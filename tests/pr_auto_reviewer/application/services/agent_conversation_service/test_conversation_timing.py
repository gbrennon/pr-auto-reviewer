"""Focused tests for cooperative timing at completed conversation turns."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import Mock, patch

import pytest

from pr_auto_reviewer.application.dtos.agent_conversation_conversation_context import (
    ConversationContext,
)
from pr_auto_reviewer.application.dtos.agent_conversation_coverage_facts import (
    CoverageFacts,
)
from pr_auto_reviewer.application.dtos.agent_conversation_loop_state import (
    ConversationLoopState,
)
from pr_auto_reviewer.application.ports.outbound.clock_port import ClockPort
from pr_auto_reviewer.application.services.agent_conversation_coverage_tracker import (
    CoverageTracker,
)
from pr_auto_reviewer.application.services.agent_conversation_dependencies import (
    AgentConversationDependencies,
)
from pr_auto_reviewer.application.services.agent_conversation_transcript_recorder import (
    ConversationTranscriptRecorder,
)
from pr_auto_reviewer.application.services.conversation_runner import (
    ConversationRunner,
)
from pr_auto_reviewer.application.services.conversation_turn_processor import (
    ConversationTurnProcessor,
)
from pr_auto_reviewer.application.services.review_timing_controller import (
    ReviewTimingController,
)
from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.exceptions.review_pause_requested_error import (
    ReviewPauseRequestedError,
)
from pr_auto_reviewer.domain.messages.commands.parse_review_turn_command import (
    ParseReviewTurnCommand,
)
from pr_auto_reviewer.domain.messages.commands.run_agent_conversation_command import (
    RunAgentConversationCommand,
)
from pr_auto_reviewer.domain.value_objects.conversation_checkpoint import (
    ConversationCheckpoint,
)
from pr_auto_reviewer.domain.value_objects.conversation_guardrails import (
    ConversationGuardrails,
)
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.conversation_purpose import (
    ConversationPurpose,
)
from pr_auto_reviewer.domain.value_objects.conversation_turn_state import (
    ConversationTurnState,
)
from pr_auto_reviewer.domain.value_objects.conversation_turn_state_machine import (
    ConversationTurnStateMachine,
)
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.phase_sequence_checkpoint import (
    PhaseSequenceCheckpoint,
)
from pr_auto_reviewer.domain.value_objects.review_checkpoint import ReviewCheckpoint
from pr_auto_reviewer.domain.value_objects.review_execution_control import (
    ReviewExecutionControl,
)
from pr_auto_reviewer.domain.value_objects.tool_call import ToolCall
from pr_auto_reviewer.domain.value_objects.tool_result import ToolResult
from pr_auto_reviewer.domain.value_objects.turn_kind import TurnKind
from pr_auto_reviewer.domain.value_objects.turn_parse_result import TurnParseResult
from pr_auto_reviewer.infrastructure.persistence.review_checkpoint_codec import (
    ReviewCheckpointCodec,
)
from tests.fakes import FakeConversationPromptRenderer
from tests.pr_auto_reviewer.application.services.fake_logger import FakeLoggerPort


class _RecordingClock:
    def __init__(self) -> None:
        self.current = datetime(2026, 12, 16, tzinfo=UTC)
        self.calls = 0

    def now(self) -> datetime:
        self.calls += 1
        return self.current

    def advance(self, seconds: float) -> None:
        self.current += timedelta(seconds=seconds)


class _ChatPort:
    def __init__(self, clock: _RecordingClock, response: str) -> None:
        self.clock = clock
        self.response = response
        self.calls = 0
        self.calls_before_clock_read: list[int] = []

    def send(
        self,
        _messages: list[ConversationMessage],
        *,
        purpose: ConversationPurpose,
        session_id: str,
        structured_output: bool = False,
    ) -> str:
        del purpose, session_id, structured_output
        self.calls += 1
        self.calls_before_clock_read.append(self.clock.calls)
        self.clock.advance(21)
        return self.response


class _ParseCommandBus:
    def __init__(self, parsed: TurnParseResult) -> None:
        self.parsed = parsed
        self.events: list[object] = []

    def dispatch(self, command: object) -> object:
        if isinstance(command, ParseReviewTurnCommand):
            return self.parsed
        self.events.append(command)
        return None


class _ToolHandler:
    def __init__(self, clock: _RecordingClock) -> None:
        self.clock = clock
        self.calls = 0
        self.clock_reads_before_completion: list[int] = []

    def process(
        self,
        state: ConversationLoopState,
        tool_call: ToolCall,
        _context: ConversationContext,
    ) -> bool:
        del tool_call
        self.calls += 1
        self.clock_reads_before_completion.append(self.clock.calls)
        self.clock.advance(21)
        state.guardrails = state.guardrails.record_tool_call()
        state.turn_state = state.turn_state.transition(
            ConversationTurnState.TOOL_REQUESTED
        )
        state.turn_state = state.turn_state.transition(
            ConversationTurnState.TOOL_EXECUTED
        )
        state.messages.append(
            ConversationMessage(
                role="user",
                content="tool completed",
                tool_result=ToolResult(status="ok", data={"content": "done"}),
            )
        )
        state.turn_state = state.turn_state.transition(
            ConversationTurnState.RESULT_DELIVERED
        )
        return False


class _VerdictHandler:
    def __init__(self, result: PhaseResult) -> None:
        self.result = result
        self.calls = 0

    def process(
        self,
        _state: ConversationLoopState,
        _parsed: TurnParseResult,
        _context: ConversationContext,
    ) -> tuple[bool, PhaseResult]:
        self.calls += 1
        return False, self.result


class TestConversationTiming:
    """Verify timing is evaluated only after a completed turn."""

    @staticmethod
    def _state() -> ConversationLoopState:
        return ConversationLoopState(
            messages=[ConversationMessage(role="user", content="start")],
            guardrails=ConversationGuardrails(max_turns=3),
            coverage=CoverageFacts(),
            seen_tool_calls=set(),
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

    @staticmethod
    def _command(
        execution_control: ReviewExecutionControl | None = None,
    ) -> RunAgentConversationCommand:
        return RunAgentConversationCommand(
            system_prompt="Review the changes.",
            repo_path=Path("/repo"),
            changed_files=["src/example.py"],
            tool_execution=object(),
            review_session="session-1",
            phase_name="bug_hunt",
            phase_index=1,
            execution_control=execution_control,
        )

    @staticmethod
    def _control() -> ReviewExecutionControl:
        return ReviewExecutionControl(
            repository="owner/repo",
            pr_number=42,
            head_sha="abc123",
            review_start_time="2026-12-16T00:00:00+00:00",
            poll_interval_seconds=10,
            threshold_seconds=20,
            current_cycle=4,
        )

    @staticmethod
    def _sequence_checkpoint(
        state: ConversationLoopState,
    ) -> PhaseSequenceCheckpoint:
        return PhaseSequenceCheckpoint(
            phase_name="bug_hunt",
            phase_index=1,
            completed_turn=state.guardrails.turn,
            completed_phase_results=(),
            completed_findings=(),
            next_phase_brief=None,
            accumulated_praise=tuple(state.accumulated_praise),
            accumulated_suggestions=tuple(state.accumulated_suggestions),
        )

    @staticmethod
    def _clock(elapsed_seconds: float) -> Mock:
        clock = Mock(spec=ClockPort)
        clock.now.return_value = datetime(2026, 12, 16, tzinfo=UTC) + timedelta(
            seconds=elapsed_seconds
        )
        return clock

    def test_controller_does_not_read_clock_without_execution_control(self) -> None:
        state = self._state()
        clock = self._clock(30)
        command = self._command()

        checkpoint = ReviewTimingController(clock).after_completed_turn(
            command, state, self._sequence_checkpoint(state)
        )

        assert checkpoint is None
        clock.now.assert_not_called()

    @pytest.mark.parametrize("elapsed_seconds", [20.0, 20.1])
    def test_controller_pauses_only_strictly_after_threshold(
        self, elapsed_seconds: float,
    ) -> None:
        state = self._state()
        state.messages.append(
            ConversationMessage(role="assistant", content="completed turn")
        )
        state.guardrails = state.guardrails.advance_turn()
        command = self._command(self._control())
        checkpoint = ReviewTimingController(self._clock(elapsed_seconds)).after_completed_turn(
            command, state, self._sequence_checkpoint(state)
        )

        if elapsed_seconds == 20.0:
            assert checkpoint is None
        else:
            assert checkpoint is not None
            assert checkpoint.active_elapsed_seconds == elapsed_seconds
            assert checkpoint.conversation_messages[-1].content == "completed turn"
            assert checkpoint.completed_turn == state.guardrails.turn

    def test_resumed_segment_ignores_prior_elapsed_for_pause_threshold(self) -> None:
        state = self._state()
        state.messages.append(
            ConversationMessage(role="assistant", content="completed turn")
        )
        state.guardrails = state.guardrails.advance_turn()
        control = ReviewExecutionControl(
            repository="owner/repo",
            pr_number=42,
            head_sha="abc123",
            review_start_time="2026-12-16T00:00:00+00:00",
            poll_interval_seconds=10,
            threshold_seconds=20,
            current_cycle=5,
            segment_start_time="2026-12-16T00:01:00+00:00",
            prior_active_elapsed_seconds=21.0,
        )

        checkpoint = ReviewTimingController(self._clock(61)).after_completed_turn(
            self._command(control), state, self._sequence_checkpoint(state)
        )

        assert checkpoint is None

    def test_resumed_segment_timing_uses_fresh_anchor_and_cumulative_elapsed(
        self,
    ) -> None:
        state = self._state()
        state.messages.append(
            ConversationMessage(role="assistant", content="completed turn")
        )
        state.guardrails = state.guardrails.advance_turn()
        control = ReviewExecutionControl(
            repository="owner/repo",
            pr_number=42,
            head_sha="abc123",
            review_start_time="2026-12-16T00:00:00+00:00",
            poll_interval_seconds=1,
            threshold_seconds=2,
            current_cycle=5,
            segment_start_time="2026-12-16T00:01:00+00:00",
            prior_active_elapsed_seconds=3.0,
        )
        command = self._command(control)
        checkpoint = ReviewTimingController(
            self._clock(62.1)
        ).after_completed_turn(
            command, state, self._sequence_checkpoint(state)
        )

        assert checkpoint is not None
        assert checkpoint.review_start_time == "2026-12-16T00:00:00+00:00"
        assert checkpoint.active_elapsed_seconds == pytest.approx(5.1)
    def test_runner_raises_pause_after_process_returns(self) -> None:
        state = self._state()
        state.messages.append(
            ConversationMessage(role="assistant", content="completed turn")
        )
        state.guardrails = state.guardrails.advance_turn()
        command = self._command(self._control())
        processor = Mock()
        processor.process.return_value = (True, None)
        dependencies = Mock(prompt_renderer=Mock())
        runner = ConversationRunner(
            dependencies,
            processor,
            Mock(),
            Mock(),
            ReviewTimingController(self._clock(21)),
        )

        with (
            patch.object(
                runner, "_initial_state", return_value=(state, object())
            ),
            pytest.raises(ReviewPauseRequestedError) as raised,
        ):
            runner.run(command)

        processor.process.assert_called_once()
        assert raised.value.outcome.completed_turn == state.guardrails.turn
        assert raised.value.checkpoint.conversation_messages[-1].content == (
            "completed turn"
        )
    def test_terminal_result_pauses_after_completed_turn(self) -> None:
        state = self._state()
        state.messages.append(
            ConversationMessage(role="assistant", content="terminal verdict")
        )
        state.guardrails = state.guardrails.advance_turn()
        command = self._command(self._control())
        processor = Mock()
        processor.process.return_value = (
            False,
            PhaseResult(llm_verdict="APPROVED"),
        )
        dependencies = Mock(prompt_renderer=Mock())
        runner = ConversationRunner(
            dependencies,
            processor,
            Mock(),
            Mock(),
            ReviewTimingController(self._clock(21)),
        )

        with (
            patch.object(
                runner, "_initial_state", return_value=(state, object())
            ),
            pytest.raises(ReviewPauseRequestedError) as raised,
        ):
            runner.run(command)

        processor.process.assert_called_once()
        assert raised.value.checkpoint.conversation_messages[-1].content == (
            "terminal verdict"
        )
        assert raised.value.outcome.completed_turn == state.guardrails.turn
    def test_terminal_result_is_checkpointed_and_codec_round_trips(self) -> None:
        state = self._state()
        state.messages.append(
            ConversationMessage(role="assistant", content="terminal verdict")
        )
        state.guardrails = state.guardrails.advance_turn()
        command = self._command(self._control())
        terminal_result = PhaseResult(llm_verdict="APPROVED")
        processor = Mock()
        processor.process.return_value = (False, terminal_result)
        dependencies = Mock(prompt_renderer=Mock())
        runner = ConversationRunner(
            dependencies,
            processor,
            Mock(),
            Mock(),
            ReviewTimingController(self._clock(21)),
        )

        with (
            patch.object(
                runner, "_initial_state", return_value=(state, object())
            ),
            pytest.raises(ReviewPauseRequestedError) as raised,
        ):
            runner.run(command)

        checkpoint = raised.value.checkpoint
        assert checkpoint.pending_terminal_result == replace(
            terminal_result,
            conversation_messages=tuple(state.messages),
        )
        encoded = ReviewCheckpointCodec.encode(checkpoint)
        restored = ReviewCheckpointCodec.decode(encoded)
        assert restored is not None
        assert restored.pending_terminal_result == checkpoint.pending_terminal_result
        legacy_payload = dict(encoded)
        legacy_payload.pop("pending_terminal_result")
        legacy = ReviewCheckpointCodec.decode(legacy_payload)
        assert legacy is not None
        assert legacy.pending_terminal_result is None
        processor.process.assert_called_once()

    def test_resume_consumes_terminal_result_without_model_turn(self) -> None:
        state = self._state()
        state.messages.append(
            ConversationMessage(role="assistant", content="terminal verdict")
        )
        state.guardrails = state.guardrails.advance_turn()
        command = self._command(self._control())
        processor = Mock()
        processor.process.return_value = (
            False,
            PhaseResult(llm_verdict="APPROVED"),
        )
        dependencies = Mock(prompt_renderer=Mock())
        runner = ConversationRunner(
            dependencies,
            processor,
            Mock(),
            Mock(),
            ReviewTimingController(self._clock(21)),
        )

        with (
            patch.object(
                runner, "_initial_state", return_value=(state, object())
            ),
            pytest.raises(ReviewPauseRequestedError) as raised,
        ):
            runner.run(command)

        checkpoint = raised.value.checkpoint
        control = command.execution_control
        assert control is not None
        resumed_control = replace(control, checkpoint=checkpoint)
        resumed_command = replace(command, execution_control=resumed_control)
        resumed_processor = Mock()
        resumed_runner = ConversationRunner(
            dependencies,
            resumed_processor,
            Mock(),
            Mock(),
            ReviewTimingController(self._clock(22)),
        )

        with patch.object(
            resumed_runner, "_initial_state", return_value=(state, object())
        ):
            result = resumed_runner.run(resumed_command)

        assert result == checkpoint.pending_terminal_result
        resumed_processor.process.assert_not_called()

    def test_resume_restores_read_evidence_and_replay_keys(self) -> None:
        command = self._command()
        context = ConversationContext(
            command=command,
            coverage=CoverageFacts(readable_changed_files=("src/example.py",)),
            initial_guardrails=ConversationGuardrails(max_turns=3),
        )
        tool_call = ToolCall(
            tool_name="read_file",
            arguments={"file": "src/example.py"},
        )
        tool_result = ToolResult(
            status="ok",
            data={"path": "src/example.py", "content": "return 1"},
        )
        messages = (
            ConversationMessage(
                role="assistant",
                content="read",
                tool_call=tool_call,
            ),
            ConversationMessage(
                role="user",
                content="result",
                tool_result=tool_result,
            ),
        )
        checkpoint = ReviewCheckpoint(
            schema_version=1,
            repository="owner/repo",
            pr_number=42,
            head_sha="abc123",
            review_session="session-1",
            review_start_time="2026-12-16T00:00:00+00:00",
            active_elapsed_seconds=21.0,
            current_attempt=0,
            feedback_round=0,
            phase_name="bug_hunt",
            phase_index=1,
            completed_turn=1,
            conversation_messages=messages,
            guardrail_counters=(("turn", 1), ("tool_calls", 1)),
            seen_tool_keys=('read_file:{"file": "src/example.py"}',),
            replayed_tool_keys=('read_file:{"file": "src/example.py"}',),
            accumulated_praise=(),
            accumulated_suggestions=(),
            current_turn_state=None,
            completed_phase_results=(),
            completed_findings=(),
            next_phase_brief=None,
            next_resume_cycle=2,
        )
        runner = ConversationRunner.__new__(ConversationRunner)
        runner._coverage_tracker = CoverageTracker()

        state, _ = runner._resumed_state(context, checkpoint)

        key = ("read_file", '{"file": "src/example.py"}')
        assert state.read_file_results[key] == tool_result
        assert state.read_file_replays[key] == 1
        assert "src/example.py" in state.coverage.read_file_paths

    def _real_runner(
        self,
        clock: _RecordingClock,
        chat: Any,
        bus: Any,
        tool_handler: Any,
        verdict_handler: Any,
    ) -> ConversationRunner:
        dependencies = AgentConversationDependencies(
            chat_port=chat,
            command_bus=bus,
            prompt_renderer=FakeConversationPromptRenderer(),
            logger=FakeLoggerPort(),
            max_turns=2,
        )
        recorder = ConversationTranscriptRecorder(None, bus, FakeLoggerPort())
        processor = ConversationTurnProcessor(
            dependencies,
            tool_handler,
            verdict_handler,
            recorder,
        )
        return ConversationRunner(
            dependencies,
            processor,
            verdict_handler,
            recorder,
            ReviewTimingController(clock),
        )

    def test_real_processor_waits_for_tool_completion_before_pausing(self) -> None:
        clock = _RecordingClock()
        chat = _ChatPort(clock, "tool response")
        bus = _ParseCommandBus(
            TurnParseResult(
                kind=TurnKind.TOOL_CALL,
                tool_call=ToolCall(
                    tool_name="read_file",
                    arguments={"file": "src/example.py"},
                ),
            )
        )
        tool_handler = _ToolHandler(clock)
        terminal = _VerdictHandler(PhaseResult(llm_verdict="APPROVED"))
        runner = self._real_runner(clock, chat, bus, tool_handler, terminal)
        command = replace(self._command(self._control()), changed_files=[])

        with pytest.raises(ReviewPauseRequestedError) as raised:
            runner.run(command)

        assert chat.calls == 1
        assert chat.calls_before_clock_read == [0]
        assert tool_handler.calls == 1
        assert tool_handler.clock_reads_before_completion == [0]
        assert terminal.calls == 0
        checkpoint = raised.value.checkpoint
        assert checkpoint.completed_turn == 1
        assert [message.content for message in checkpoint.conversation_messages] == [
            "Review the changes.",
            "rendered:initial_user",
            "tool response",
            "tool completed",
        ]
        assert checkpoint.conversation_messages[-1].tool_result is not None
        assert clock.calls == 1

    def test_real_processor_checkpoints_terminal_result_after_model_returns(
        self,
    ) -> None:
        clock = _RecordingClock()
        chat = _ChatPort(clock, "terminal response")
        bus = _ParseCommandBus(
            TurnParseResult(
                kind=TurnKind.VERDICT,
                metadata={
                    "verdict": "approved",
                    "reason": "clean",
                    "summary": "done",
                    "items": [],
                    "suggestions": [],
                    "praise": [],
                },
            )
        )
        tool_handler = _ToolHandler(clock)
        terminal = _VerdictHandler(PhaseResult(llm_verdict="APPROVED"))
        runner = self._real_runner(clock, chat, bus, tool_handler, terminal)
        command = replace(self._command(self._control()), changed_files=[])

        with pytest.raises(ReviewPauseRequestedError) as raised:
            runner.run(command)

        assert chat.calls == 1
        assert chat.calls_before_clock_read == [0]
        assert tool_handler.calls == 0
        assert terminal.calls == 1
        checkpoint = raised.value.checkpoint
        assert checkpoint.completed_turn == 1
        assert checkpoint.pending_terminal_result is not None
        assert checkpoint.pending_terminal_result.llm_verdict == "APPROVED"
        assert checkpoint.pending_terminal_result.conversation_messages == (
            checkpoint.conversation_messages
        )
        assert checkpoint.conversation_messages[-1].content == "terminal response"
        assert clock.calls == 1

    def test_checkpoint_codec_round_trips_every_resumable_field(self) -> None:
        tool_call = ToolCall(
            tool_name="read_file",
            arguments={"file": "src/app.py"},
        )
        tool_result = ToolResult(
            status="ok",
            data={"path": "src/app.py", "content": "return 1"},
        )
        messages = (
            ConversationMessage(role="system", content="system"),
            ConversationMessage(
                role="assistant",
                content="inspect",
                tool_call=tool_call,
            ),
            ConversationMessage(
                role="user",
                content="tool result",
                tool_result=tool_result,
            ),
        )
        turn_state = ConversationTurnStateMachine.initial()
        finding = ReviewFinding(
            id="f-1",
            severity="minor",
            category="quality",
            file_path="src/app.py",
            description="Use a clearer name.",
        )
        terminal = PhaseResult(
            items=[finding],
            llm_verdict="APPROVED",
            llm_reason="clean",
            llm_summary="done",
            llm_suggestions=[{"file": "src/app.py", "text": "rename"}],
            llm_praise=[{"file": "src/app.py", "text": "covered"}],
            turn_count=4,
            read_file_calls=1,
            read_file_paths=("src/app.py",),
            conversation_messages=messages,
        )
        sequence = PhaseSequenceCheckpoint(
            phase_name="bug_hunt",
            phase_index=1,
            completed_turn=4,
            completed_phase_results=(terminal,),
            completed_findings=(finding,),
            next_phase_brief="Continue the review.",
            accumulated_praise=({"text": "covered"},),
            accumulated_suggestions=({"text": "rename"},),
        )
        checkpoint = ReviewCheckpoint(
            schema_version=1,
            repository="owner/repo",
            pr_number=42,
            head_sha="abc123",
            review_session="session-1",
            review_start_time="2026-12-16T00:00:00+00:00",
            active_elapsed_seconds=23.5,
            current_attempt=2,
            feedback_round=3,
            phase_name="bug_hunt",
            phase_index=1,
            completed_turn=4,
            conversation_messages=messages,
            guardrail_counters=(
                ("demands_issued", 1),
                ("turn", 4),
                ("consecutive_empty", 0),
                ("consecutive_unparseable", 1),
                ("tool_calls", 1),
            ),
            seen_tool_keys=('read_file:{"file": "src/app.py"}',),
            replayed_tool_keys=('read_file:{"file": "src/app.py"}',),
            accumulated_praise=({"text": "covered"},),
            accumulated_suggestions=({"text": "rename"},),
            current_turn_state=ConversationCheckpoint(
                messages=messages,
                guardrail_counters=(("turn", 4),),
                seen_tool_keys=('read_file:{"file": "src/app.py"}',),
                replayed_tool_keys=('read_file:{"file": "src/app.py"}',),
                current_turn_state=turn_state,
            ),
            completed_phase_results=(sequence,),
            completed_findings=(finding,),
            next_phase_brief="Continue the review.",
            next_resume_cycle=5,
            checkpoint_id="owner/repo:42:abc123:1:4",
            claimed_by_pid=777,
            pending_terminal_result=terminal,
        )

        restored = ReviewCheckpointCodec.decode(ReviewCheckpointCodec.encode(checkpoint))

        assert restored == checkpoint
        assert restored is not None
        assert restored.conversation_messages[1].tool_call == tool_call
        assert restored.conversation_messages[2].tool_result == tool_result
        assert restored.current_turn_state is not None
        assert restored.current_turn_state.current_turn_state == turn_state
        assert restored.completed_phase_results[0].completed_findings == (finding,)
        assert restored.pending_terminal_result == terminal
