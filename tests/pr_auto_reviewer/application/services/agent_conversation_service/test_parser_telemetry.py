from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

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
from pr_auto_reviewer.application.services.agent_conversation_dependencies import (
    AgentConversationDependencies,
)
from pr_auto_reviewer.application.services.conversation_turn_processor import (
    ConversationTurnProcessor,
)
from pr_auto_reviewer.domain.exceptions.unparseable_review_response_error import (
    UnparseableReviewResponseError,
)
from pr_auto_reviewer.domain.messages.commands.parse_review_turn_command import (
    ParseReviewTurnCommand,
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
from pr_auto_reviewer.domain.value_objects.turn_kind import TurnKind
from pr_auto_reviewer.domain.value_objects.turn_parse_result import TurnParseResult
from tests.fakes import FakeConversationPromptRenderer
from tests.pr_auto_reviewer.application.services.fake_logger import FakeLoggerPort


class _Chat:
    def send(
        self,
        _messages: list[ConversationMessage],
        *,
        purpose: object,
        session_id: str,
        structured_output: bool = False,
    ) -> str:
        del purpose, session_id, structured_output
        return "model output"

    def reset_budget(self) -> None:
        return None


class _ParserBus:
    def dispatch(self, command: object) -> TurnParseResult:
        assert isinstance(command, ParseReviewTurnCommand)
        return TurnParseResult(kind=TurnKind.UNPARSEABLE)


class _ToolHandler:
    def process(self, *_args: object) -> bool:
        raise AssertionError("unparseable responses must not execute tools")


class _VerdictHandler:
    def process(self, *_args: object) -> tuple[bool, Any]:
        raise AssertionError("unparseable responses must not handle verdicts")


class _Recorder:
    def publish_parsed(self, *_args: object) -> None:
        return None

    def record(self, *_args: object) -> None:
        return None


class TestParserTelemetry:
    @staticmethod
    def _state() -> ConversationLoopState:
        return ConversationLoopState(
            messages=[ConversationMessage(role="user", content="prompt")],
            guardrails=ConversationGuardrails(
                max_turns=2,
                max_unparseable_responses=1,
            ),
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

    def test_unparseable_response_records_parser_failure_and_real_phase_index(
        self,
    ) -> None:
        logger = FakeLoggerPort()
        dependencies = AgentConversationDependencies(
            chat_port=_Chat(),
            command_bus=_ParserBus(),
            prompt_renderer=FakeConversationPromptRenderer(),
            logger=logger,
            max_turns=2,
            max_unparseable_responses=1,
        )
        processor = ConversationTurnProcessor(
            dependencies,
            _ToolHandler(),
            _VerdictHandler(),
            _Recorder(),
        )
        command = RunAgentConversationCommand(
            system_prompt="Review the change",
            repo_path=Path("/repo"),
            changed_files=["src/example.py"],
            tool_execution=object(),
            review_session="review-session",
            phase_name="security review",
            phase_index=3,
        )
        context = ConversationContext(
            command, CoverageFacts(), dependencies.build_guardrails()
        )

        with pytest.raises(UnparseableReviewResponseError):
            processor.process(self._state(), context)

        telemetry = [
            message
            for level, message in logger.calls
            if level == "info" and message.startswith("review_telemetry")
        ]
        assert len(telemetry) == 1
        assert "event=peer_llm_turn" in telemetry[0]
        assert "phase_index=3" in telemetry[0]
        assert "parse_kind=unparseable" in telemetry[0]
        assert "parse_kind=transport_completed" not in telemetry[0]
        assert "parse_kind=unparseable" in telemetry[0]
        assert "parse_kind=transport_completed" not in telemetry[0]

    def test_unparseable_response_after_verdict_nudge_fails_immediately(
        self,
    ) -> None:
        logger = FakeLoggerPort()
        dependencies = AgentConversationDependencies(
            chat_port=_Chat(),
            command_bus=_ParserBus(),
            prompt_renderer=FakeConversationPromptRenderer(),
            logger=logger,
            max_turns=4,
            max_unparseable_responses=3,
        )
        processor = ConversationTurnProcessor(
            dependencies,
            _ToolHandler(),
            _VerdictHandler(),
            _Recorder(),
        )
        command = RunAgentConversationCommand(
            system_prompt="Review the change",
            repo_path=Path("/repo"),
            changed_files=["src/example.py"],
            tool_execution=object(),
            review_session="review-session",
            phase_name="security review",
            phase_index=3,
        )
        context = ConversationContext(
            command, CoverageFacts(), dependencies.build_guardrails()
        )
        state = replace(
            self._state(),
            guardrails=ConversationGuardrails(
                max_turns=4,
                max_unparseable_responses=3,
            ),
            verdict_nudged=True,
        )

        with pytest.raises(
            UnparseableReviewResponseError, match="unparseable response"
        ):
            processor.process(state, context)

        assert state.guardrails.consecutive_unparseable == 1
        assert len(state.messages) == 1
