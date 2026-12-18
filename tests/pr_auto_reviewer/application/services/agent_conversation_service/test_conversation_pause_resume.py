from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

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
