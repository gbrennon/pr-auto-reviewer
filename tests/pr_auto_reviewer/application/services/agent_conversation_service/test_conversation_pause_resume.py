import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from pr_auto_reviewer.application.dtos.phase_result_payload_codec import (
    PhaseResultPayloadCodec,
)
from pr_auto_reviewer.application.services.agent_conversation_command_runner import (
    AgentConversationCommandRunner,
)
from pr_auto_reviewer.application.services.agent_conversation_dependencies import (
    AgentConversationDependencies,
)
from pr_auto_reviewer.application.services.review_execution_control_service import (
    ReviewExecutionControlService,
)
from pr_auto_reviewer.application.services.review_timing_controller import (
    ReviewTimingController,
)
from pr_auto_reviewer.domain.exceptions.review_pause_requested_error import (
    ReviewPauseRequestedError,
)
from pr_auto_reviewer.domain.messages.commands.run_agent_conversation_command import (
    RunAgentConversationCommand,
)
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.guardrail_scaling_config import (
    GuardrailScalingConfig,
)
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.review_checkpoint import ReviewCheckpoint
from pr_auto_reviewer.domain.value_objects.review_time_policy import ReviewTimePolicy
from pr_auto_reviewer.domain.value_objects.tool_call import ToolCall
from pr_auto_reviewer.domain.value_objects.tool_result import ToolResult
from pr_auto_reviewer.domain.value_objects.turn_kind import TurnKind
from pr_auto_reviewer.domain.value_objects.turn_parse_result import TurnParseResult
from pr_auto_reviewer.infrastructure.persistence.json_daemon_runtime_state_store import (
    JsonDaemonRuntimeStateStore,
)


class TestConversationPauseResume:
    @staticmethod
    def _dependencies(
        chat,
        bus,
        clock,
        coordinator,
        max_turns: int,
    ) -> AgentConversationDependencies:
        return AgentConversationDependencies(
            chat_port=chat,
            command_bus=bus,
            prompt_renderer=MagicMock(
                render=MagicMock(
                    return_value=ConversationMessage(role="user", content="prompt")
                )
            ),
            logger=MagicMock(),
            max_turns=max_turns,
            guardrail_scaling=GuardrailScalingConfig(
                min_turns_base=0,
                max_turns_base=max_turns,
                max_turns_cap=max_turns,
                max_tool_calls_base=1,
            ),
            timing_controller=ReviewTimingController(
                clock,
                ReviewTimePolicy(poll_interval_seconds=1, threshold_seconds=1),
            ),
            execution_control_service=coordinator,
        )

    @staticmethod
    def _command(tmp_path: Path, control) -> RunAgentConversationCommand:
        return RunAgentConversationCommand(
            system_prompt="Review the changes.",
            repo_path=tmp_path,
            changed_files=[],
            tool_execution=SimpleNamespace(
                execute_tool=lambda tool_call: ToolResult(
                    status="success", data={"output": "ok"}
                )
            ),
            phase_name="branch",
            review_session=control.review_session,
            model="test-model",
            execution_control=control,
        )

    @staticmethod
    def _first_dispatches() -> list[TurnParseResult | None]:
        return [
            TurnParseResult(
                kind=TurnKind.TOOL_CALL,
                tool_call=ToolCall(
                    tool_name="search_codebase", arguments={"query": "x"},
                ),
            ),
            None,
            TurnParseResult(kind=TurnKind.UNPARSEABLE),
            None,
        ]

    @staticmethod
    def _second_dispatches() -> list[TurnParseResult | None]:
        return [
            TurnParseResult(
                kind=TurnKind.VERDICT,
                raw_items=[],
                metadata={
                    "verdict": "approved",
                    "reason": "LGTM",
                    "summary": "No issues found.",
                    "suggestions": [],
                    "praise": [],
                },
            ),
            None,
            TurnParseResult(kind=TurnKind.UNPARSEABLE),
            None,
        ]

    def _run_pause(self, tmp_path, coordinator, control, clock):
        chat = MagicMock()
        chat.send.side_effect = ["tool-response", "not-a-verdict"]
        bus = MagicMock()
        bus.dispatch.side_effect = self._first_dispatches()
        runner = AgentConversationCommandRunner(
            self._dependencies(chat, bus, clock, coordinator, 1)
        )
        clock.value = 102.0
        with pytest.raises(ReviewPauseRequestedError):
            runner.run(self._command(tmp_path, control))

    def _run_resume(self, tmp_path, coordinator, control, clock):
        chat = MagicMock()
        chat.send.side_effect = ["verdict", "metadata"]
        bus = MagicMock()
        bus.dispatch.side_effect = self._second_dispatches()
        runner = AgentConversationCommandRunner(
            self._dependencies(chat, bus, clock, coordinator, 3)
        )
        return runner.run(self._command(tmp_path, control))

    def test_pause_resume_restores_protocol_state_and_clears_checkpoint(
        self, tmp_path: Path,
    ) -> None:
        store = JsonDaemonRuntimeStateStore(tmp_path / "daemon-status.json")
        clock = SimpleNamespace(value=100.0)
        clock.now = lambda: clock.value
        policy = ReviewTimePolicy(poll_interval_seconds=1, threshold_seconds=1)
        first_coordinator = ReviewExecutionControlService(store, clock, policy)
        prepared = first_coordinator.prepare(
            "owner/repo", 1, "sha-proof", 0, manual=True,
        )
        assert prepared.control is not None

        self._run_pause(tmp_path, first_coordinator, prepared.control, clock)

        checkpoint = store.read_checkpoint("owner/repo", 1)
        assert checkpoint is not None
        assert checkpoint.review_session == prepared.control.review_session
        assert checkpoint.current_turn == 1
        assert dict(checkpoint.counters)["turn"] == 1
        assert checkpoint.turn_state == "result_delivered"
        assert checkpoint.completed_tool_cycles == 0

        second_coordinator = ReviewExecutionControlService(store, clock, policy)
        resumed = second_coordinator.prepare(
            "owner/repo", 1, "sha-proof", 1, manual=True,
        )
        assert resumed.control is not None
        assert resumed.control.review_session == checkpoint.review_session
        assert resumed.control.current_turn == 1

        result = self._run_resume(tmp_path, second_coordinator, resumed.control, clock)
        assert result.llm_verdict == "approved"
        second_coordinator.finalize(
            resumed.control,
            paused=False,
            failed=False,
            repository="owner/repo",
            pr_number=1,
            head_sha="sha-proof",
        )
        assert store.read_checkpoint("owner/repo", 1) is None

    def test_terminal_verdict_crossing_boundary_is_checkpointed(
        self, tmp_path: Path,
    ) -> None:
        store = JsonDaemonRuntimeStateStore(tmp_path / "daemon-status.json")
        clock = SimpleNamespace(value=100.0)
        clock.now = lambda: clock.value
        policy = ReviewTimePolicy(poll_interval_seconds=1, threshold_seconds=1)
        coordinator = ReviewExecutionControlService(store, clock, policy)
        prepared = coordinator.prepare(
            "owner/repo", 1, "sha-terminal", 0, manual=True,
        )
        assert prepared.control is not None

        chat = MagicMock()
        responses = iter(["tool-response", "verdict", "metadata"])

        def send(*_args, **_kwargs):
            response = next(responses)
            if response == "verdict":
                clock.value = 102.0
            return response

        chat.send.side_effect = send
        bus = MagicMock()
        parsed_results = iter(
            [
                TurnParseResult(
                    kind=TurnKind.TOOL_CALL,
                    tool_call=ToolCall(
                        tool_name="search_codebase", arguments={"query": "x"},
                    ),
                ),
                TurnParseResult(
                    kind=TurnKind.VERDICT,
                    raw_items=[],
                    metadata={
                        "verdict": "approved",
                        "reason": "LGTM",
                        "summary": "No issues found.",
                        "suggestions": [],
                        "praise": [],
                    },
                ),
            ]
        )

        def dispatch(event):
            if event.__class__.__name__ == "ParseReviewTurnCommand":
                return next(parsed_results, None)
            return None

        bus.dispatch.side_effect = dispatch
        runner = AgentConversationCommandRunner(
            self._dependencies(chat, bus, clock, coordinator, 3)
        )

        with pytest.raises(ReviewPauseRequestedError):
            runner.run(self._command(tmp_path, prepared.control))

        checkpoint = store.read_checkpoint("owner/repo", 1)
        assert checkpoint is not None
        assert checkpoint.pending_terminal_result
        assert chat.send.call_count == 2

        resumed_coordinator = ReviewExecutionControlService(
            store, clock, policy,
        )
        resumed = resumed_coordinator.prepare(
            "owner/repo", 1, "sha-terminal", 1, manual=True,
        )
        assert resumed.control is not None
        resumed_chat = MagicMock()
        resumed_bus = MagicMock()
        resumed_runner = AgentConversationCommandRunner(
            self._dependencies(
                resumed_chat,
                resumed_bus,
                clock,
                resumed_coordinator,
                3,
            )
        )

        resumed_result = resumed_runner.run(
            self._command(tmp_path, resumed.control),
        )

        assert resumed_result.llm_verdict == "approved"
        resumed_chat.send.assert_not_called()
        resumed_bus.dispatch.assert_not_called()

    def test_unparseable_boundary_crossing_pauses_before_fail_closed_error(
        self, tmp_path: Path,
    ) -> None:
        store = JsonDaemonRuntimeStateStore(tmp_path / "daemon-status.json")
        clock = SimpleNamespace(value=100.0)
        clock.now = lambda: clock.value
        policy = ReviewTimePolicy(poll_interval_seconds=1, threshold_seconds=1)
        coordinator = ReviewExecutionControlService(store, clock, policy)
        prepared = coordinator.prepare(
            "owner/repo", 1, "sha-unparseable", 0, manual=True,
        )
        assert prepared.control is not None

        chat = MagicMock()
        response_count = 0

        def send(*_args, **_kwargs):
            nonlocal response_count
            response_count += 1
            if response_count == 3:
                clock.value = 102.0
            return f"unparseable-{response_count}"

        chat.send.side_effect = send
        bus = MagicMock()
        bus.dispatch.return_value = TurnParseResult(kind=TurnKind.UNPARSEABLE)
        dependencies = self._dependencies(
            chat, bus, clock, coordinator, 10,
        )
        runner = AgentConversationCommandRunner(dependencies)

        with pytest.raises(ReviewPauseRequestedError):
            runner.run(self._command(tmp_path, prepared.control))

        checkpoint = store.read_checkpoint("owner/repo", 1)
        assert checkpoint is not None
        assert checkpoint.phase_name == "branch"
        assert checkpoint.current_turn == 3
        assert dict(checkpoint.counters)["turn"] == 3
        assert chat.send.call_count == 3
        assert any(
            "review_turn_unparseable" in call.args[0]
            for call in dependencies.logger.warning.call_args_list
        )

    def test_pending_terminal_result_is_consumed_without_model_request(
        self, tmp_path: Path,
    ) -> None:
        result_payload = PhaseResultPayloadCodec.to_payload(
            PhaseResult(
                llm_verdict="approved",
                llm_reason="No issue",
                llm_summary="Everything is sound.",
                llm_suggestions=[{"title": "Improve docs"}],
                llm_praise=[{"title": "Clear code"}],
                turn_count=5,
                read_file_calls=2,
                read_file_paths=("src/example.py",),
                conversation_messages=(
                    ConversationMessage(role="assistant", content="verdict"),
                ),
            )
        )
        store = JsonDaemonRuntimeStateStore(tmp_path / "daemon-status.json")
        store.save_checkpoint(
            ReviewCheckpoint(
                checkpoint_id="checkpoint-pending",
                repository="owner/repo",
                pr_number=1,
                head_sha="sha-pending",
                review_session="session-pending",
                review_start_time=1.0,
                active_elapsed_seconds=4.0,
                segment_start_time=4.0,
                threshold_seconds=600,
                next_resume_cycle=1,
                phase_name="branch",
                phase_index=0,
                messages=(("assistant", "verdict"),),
                pending_terminal_result=(
                    tuple("payload"),
                    tuple(json.dumps(result_payload, sort_keys=True)),
                ),
            )
        )
        clock = SimpleNamespace(value=5.0)
        clock.now = lambda: clock.value
        coordinator = ReviewExecutionControlService(
            store,
            clock,
            ReviewTimePolicy(poll_interval_seconds=1, threshold_seconds=600),
        )
        prepared = coordinator.prepare(
            "owner/repo", 1, "sha-pending", 1, manual=True,
        )
        assert prepared.control is not None
        chat = MagicMock()
        bus = MagicMock()
        runner = AgentConversationCommandRunner(
            self._dependencies(chat, bus, clock, coordinator, 1)
        )

        result = runner.run(self._command(tmp_path, prepared.control))

        assert result.llm_verdict == "approved"
        assert result.llm_reason == "No issue"
        assert result.llm_summary == "Everything is sound."
        assert result.llm_suggestions == [{"title": "Improve docs"}]
        assert result.llm_praise == [{"title": "Clear code"}]
        assert result.conversation_messages == (
            ConversationMessage(role="assistant", content="verdict"),
        )
        chat.send.assert_not_called()
        bus.dispatch.assert_not_called()
