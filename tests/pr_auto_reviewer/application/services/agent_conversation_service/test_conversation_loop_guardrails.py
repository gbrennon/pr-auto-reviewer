from dataclasses import replace
from itertools import cycle

import pytest

from pr_auto_reviewer.domain.exceptions.max_turns_exceeded_error import (
    MaxTurnsExceededError,
)
from pr_auto_reviewer.domain.exceptions.review_budget_exhausted_error import (
    ReviewBudgetExhaustedError,
)
from pr_auto_reviewer.domain.exceptions.review_verdict_error import ReviewVerdictError
from pr_auto_reviewer.domain.exceptions.unparseable_review_response_error import (
    UnparseableReviewResponseError,
)
from pr_auto_reviewer.domain.value_objects.conversation_guardrails import (
    ConversationGuardrails,
)
from pr_auto_reviewer.domain.value_objects.conversation_purpose import (
    ConversationPurpose,
)
from pr_auto_reviewer.domain.value_objects.guardrail_scaling_config import (
    GuardrailScalingConfig,
)

from ._helpers import *


class TestConversationLoopGuardrails:
    """Guardrail behaviour of the AgentConversationService loop."""

    @pytest.mark.parametrize(
        "purpose",
        (
            ConversationPurpose.REVIEWER_PHASE,
            ConversationPurpose.ENGINEER_PHASE,
            ConversationPurpose.ARCHITECT_PHASE,
            ConversationPurpose.ADVISOR_TURN,
            ConversationPurpose.ADVISOR_PHASE,
            ConversationPurpose.MANAGER_BRIEF,
        ),
    )
    def test_agent_budget_session_is_scoped_to_phase(self, purpose) -> None:
        session_id = AgentConversationCommandRunner._budget_session_id(
            "review-1", "bug-hunt-diff", purpose,
        )

        expected_role = {
            ConversationPurpose.REVIEWER_PHASE: "reviewer",
            ConversationPurpose.ENGINEER_PHASE: "engineer",
            ConversationPurpose.ARCHITECT_PHASE: "architect",
            ConversationPurpose.ADVISOR_TURN: "advisor",
            ConversationPurpose.ADVISOR_PHASE: "advisor",
            ConversationPurpose.MANAGER_BRIEF: "manager",
        }[purpose]
        assert session_id == (
            f"review-1:phase:bug-hunt-diff:role:{expected_role}"
        )

    def test_agent_budget_session_is_scoped_to_role(self) -> None:
        session_id = AgentConversationCommandRunner._budget_session_id(
            "review-1", "bug-hunt-diff", ConversationPurpose.ENGINEER_PHASE,
            "engineer",
        )

        assert session_id == "review-1:phase:bug-hunt-diff:role:engineer"

    def test_verdict_without_tools_is_demanded_then_accepted_after_tool_call(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        mock_chat_port.send.side_effect = [
            "verdict", "tool", "accepted",
        ]
        mock_command_bus.dispatch.side_effect = [
            _verdict_parse(), None,
            _tool_parse(), None,
            _verdict_parse(), None, None,
        ]

        service = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=10,
            prompt_renderer=FakeContextPromptRenderer(),
        )
        command = replace(
            _command(_StubToolExecution()),
            subagent_role="engineer",
        )
        result = service.run(command)

        assert result.llm_verdict == "approved"
        assert {
            call.kwargs["session_id"]
            for call in mock_chat_port.send.call_args_list
        } == {"test-session:phase:phase:role:engineer"}
        assert mock_chat_port.send.call_count == 4
        second_messages = mock_chat_port.send.call_args_list[1][0][0]
        demand_seen = any(
            EXPLORATION_DEMAND in message.content
            for message in second_messages
        )
        assert demand_seen

    def test_changes_requested_verdict_is_conclusive_with_partial_coverage(
        self, mock_chat_port, mock_command_bus, tmp_path,
    ) -> None:
        first_file = tmp_path / "first.py"
        second_file = tmp_path / "second.py"
        first_file.write_text("first = True\n")
        second_file.write_text("second = True\n")
        command = RunAgentConversationCommand(
            system_prompt="Review the changes.",
            repo_path=tmp_path,
            changed_files=["first.py", "second.py"],
            tool_execution=MagicMock(),
            phase_name="phase",
            review_session="test-session",
            model="test-model",
        )
        first_tool = ToolCall(
            tool_name="read_file", arguments={"file": "first.py"}
        )
        changes_requested = TurnParseResult(
            kind=TurnKind.VERDICT,
            raw_items=[{"file": "first.py", "description": "Found a defect"}],
            metadata={
                "verdict": "changes_requested",
                "reason": "The inspected file has a defect.",
                "summary": "One issue is confirmed.",
                "suggestions": [],
                "praise": [],
            },
        )
        mock_chat_port.send.side_effect = [
            "first tool", "verdict", *("metadata" for _ in range(20)),
        ]
        mock_command_bus.dispatch.side_effect = [
            TurnParseResult(kind=TurnKind.TOOL_CALL, tool_call=first_tool),
            None,
            changes_requested,
            None,
            *(TurnParseResult(kind=TurnKind.UNPARSEABLE) for _ in range(20)),
        ]
        command.tool_execution.execute_tool.return_value = ToolResult(
            status="ok", data={"path": "first.py"}
        )

        result = _agent_service(
            chat_port=mock_chat_port,
            command_bus=mock_command_bus,
            max_turns=2,
            prompt_renderer=FakeContextPromptRenderer(),
        ).run(command)

        assert result.llm_verdict == "changes_requested"
        assert result.read_file_paths == ("first.py",)
        assert result.unread_changed_files == ("second.py",)

    def test_verdict_waits_for_every_readable_changed_file(
        self, mock_chat_port, mock_command_bus, tmp_path,
    ) -> None:
        first_file = tmp_path / "first.py"
        second_file = tmp_path / "second.py"
        first_file.write_text("first = True\n")
        second_file.write_text("second = True\n")
        command = RunAgentConversationCommand(
            system_prompt="Review the changes.",
            repo_path=tmp_path,
            changed_files=["first.py", "second.py"],
            tool_execution=MagicMock(),
            phase_name="phase",
            review_session="test-session",
            model="test-model",
        )
        first_tool = ToolCall(
            tool_name="read_file", arguments={"file": "first.py"}
        )
        second_tool = ToolCall(
            tool_name="read_file", arguments={"file": "second.py"}
        )
        mock_chat_port.send.side_effect = [
            "first tool", "verdict", "second tool", "verdict", None,
        ]
        mock_command_bus.dispatch.side_effect = [
            TurnParseResult(kind=TurnKind.TOOL_CALL, tool_call=first_tool),
            None,
            _verdict_parse(),
            None,
            TurnParseResult(kind=TurnKind.TOOL_CALL, tool_call=second_tool),
            None,
            _verdict_parse(),
            None,
            None,
        ]
        command.tool_execution.execute_tool.side_effect = [
            ToolResult(status="ok", data={"path": "first.py"}),
            ToolResult(status="ok", data={"path": "second.py"}),
            ToolResult(status="ok", data={"path": "second.py"}),
        ]

        result = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=10,
            prompt_renderer=FakeContextPromptRenderer(),
        ).run(command)

        assert result.read_file_paths == ("first.py", "second.py")
        assert result.unread_changed_files == ()
        demand_seen = any(
            "second.py" in message.content
            for call in mock_chat_port.send.call_args_list
            for message in call[0][0]
        )
        assert demand_seen

    def test_verdict_requires_only_explicit_coverage_files(
        self, mock_chat_port, mock_command_bus, tmp_path,
    ) -> None:
        first_file = tmp_path / "first.py"
        second_file = tmp_path / "second.py"
        first_file.write_text("first = True\n")
        second_file.write_text("second = True\n")
        command = RunAgentConversationCommand(
            system_prompt="Review the changes.",
            repo_path=tmp_path,
            changed_files=["first.py", "second.py"],
            coverage_files=("first.py",),
            tool_execution=MagicMock(),
            phase_name="phase",
            review_session="test-session",
            model="test-model",
        )
        first_tool = ToolCall(
            tool_name="read_file", arguments={"file": "first.py"}
        )
        mock_chat_port.send.side_effect = ["first tool", "verdict", None]
        mock_command_bus.dispatch.side_effect = [
            TurnParseResult(kind=TurnKind.TOOL_CALL, tool_call=first_tool),
            None,
            _verdict_parse(),
            None,
            None,
        ]
        command.tool_execution.execute_tool.return_value = ToolResult(
            status="ok", data={"path": "first.py"},
        )

        result = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=10,
            prompt_renderer=FakeContextPromptRenderer(),
        ).run(command)

        assert result.llm_verdict == "approved"
        assert result.read_file_paths == ("first.py",)
        assert result.unread_changed_files == ()

    def test_verdict_repeated_without_tools_is_refused(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        mock_chat_port.send.side_effect = [
            "verdict", "verdict", "verdict",
        ]
        mock_command_bus.dispatch.side_effect = [
            _verdict_parse(), None,
            _verdict_parse(), None,
            _verdict_parse(), None,
        ]

        service = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=10,
            prompt_renderer=FakeContextPromptRenderer(),
        )

        try:
            service.run(_command(_StubToolExecution()))
            assert False, "Expected MaxTurnsExceededError"
        except MaxTurnsExceededError as e:
            assert "refused exploration" in str(e).lower()
    def test_verdict_after_tool_call_is_accepted_without_demand(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        mock_chat_port.send.side_effect = ["tool", "verdict"]
        mock_command_bus.dispatch.side_effect = [
            _tool_parse(),
            None,
            _verdict_parse(),
            None,
            None,
        ]
        tool_execution = MagicMock()
        tool_execution.execute_tool.return_value = ToolResult(
            status="success", data={"ok": True}
        )

        service = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=10,
            prompt_renderer=FakeContextPromptRenderer(),
        )
        result = service.run(_command(tool_execution))

        assert result.llm_verdict == "approved"
        assert mock_chat_port.send.call_count == 3
        follow_up_messages = mock_chat_port.send.call_args_list[1].args[0]
        tool_messages = [
            message for message in follow_up_messages
            if message.tool_call is not None or message.tool_result is not None
        ]
        assert [message.role for message in tool_messages] == ["assistant", "user"]
        assert tool_messages[0].tool_call is not None
        assert tool_messages[1].tool_result == ToolResult(
            status="success", data={"ok": True}
        )
        sent_messages = [
            message
            for call in mock_chat_port.send.call_args_list
            for message in call[0][0]
        ]
        assert not any(
            EXPLORATION_DEMAND in message.content
            for message in sent_messages
        )

    def test_derive_pr_identifier_with_matching_repo(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        service = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=10,
            prompt_renderer=FakeContextPromptRenderer(),
        )
        result = service._derive_pr_identifier(
            Path("/repos/owner_repo_42")
        )
        assert result == "owner/repo#42"

    def test_derive_pr_identifier_without_repo(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        service = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=10,
            prompt_renderer=FakeContextPromptRenderer(),
        )
        result = service._derive_pr_identifier(None)
        assert result == "unknown"

    def test_derive_pr_identifier_with_non_matching_path(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        service = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=10,
            prompt_renderer=FakeContextPromptRenderer(),
        )
        result = service._derive_pr_identifier(Path("/some/other/path"))
        assert result == "path"

    def test_find_mentioned_file_basename_match(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        service = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=10,
            prompt_renderer=FakeContextPromptRenderer(),
        )
        result = service._find_mentioned_file(
            "src/client.py is the file", ["src/client.py"]
        )
        assert result == "src/client.py"

    def test_find_mentioned_file_stem_match(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        service = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=10,
            prompt_renderer=FakeContextPromptRenderer(),
        )
        result = service._find_mentioned_file(
            "client python file", ["src/client.py"]
        )
        assert result == "src/client.py"

    def test_find_mentioned_file_no_match(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        service = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=10,
            prompt_renderer=FakeContextPromptRenderer(),
        )
        result = service._find_mentioned_file(
            "other file", ["src/client.py"]
        )
        assert result == ""

    def test_find_mentioned_file_empty_text(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        service = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=10,
            prompt_renderer=FakeContextPromptRenderer(),
        )
        result = service._find_mentioned_file(
            "", ["src/client.py"]
        )
        assert result == ""

    def test_find_mentioned_file_empty_changed_files(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        service = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=10,
            prompt_renderer=FakeContextPromptRenderer(),
        )
        result = service._find_mentioned_file(
            "something", []
        )
        assert result == ""

    def test_log_conversation_debug_emits_through_logger_port(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        logger = FakeLogger()
        service = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            conversation_logger=None,
            logger=logger,
            max_turns=10,
            prompt_renderer=FakeContextPromptRenderer(),
        )
        phase_result = PhaseResult(
            items=[],
            llm_verdict="approved",
            llm_reason="LGTM",
            llm_summary="none",
            llm_suggestions=[],
            llm_praise=[],
        )
        messages = [
            ConversationMessage(role="user", content="test") for _ in range(2)
        ]
        service._log_conversation_debug(
            "test_phase", messages, 2, phase_result,
        )
        assert ("debug", "=== Conversation: test_phase (turns=2, verdict=approved, items=0) ===") in logger.calls
        assert ("debug", "--- user ---\ntest") in logger.calls

    def test_log_conversation_debug_does_not_check_logger_level(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        logger = FakeLogger()
        service = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            conversation_logger=None,
            logger=logger,
            max_turns=10,
            prompt_renderer=FakeContextPromptRenderer(),
        )
        phase_result = PhaseResult(
            items=[],
            llm_verdict="approved",
            llm_reason="LGTM",
            llm_summary="none",
            llm_suggestions=[],
            llm_praise=[],
        )
        service._log_conversation_debug(
            "test-phase",
            [ConversationMessage(role="user", content="test")],
            1,
            phase_result,
        )
        assert any(level == "debug" for level, _message in logger.calls)

    def test_run_empty_response_then_verd(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        mock_chat_port.send.side_effect = [
            "", "tool", "verdict",
        ]
        mock_command_bus.dispatch.side_effect = [
            _tool_parse(), None,
            _verdict_parse(), None, None,
        ]

        service = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=10,
            prompt_renderer=FakeContextPromptRenderer(),
        )
        result = service.run(_command(_StubToolExecution()))

        assert result.llm_verdict == "approved"
        assert mock_chat_port.send.call_count == 4

    def test_run_unparseable_response_then_verd(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        mock_chat_port.send.side_effect = [
            "not json", "tool", "verdict",
        ]
        mock_command_bus.dispatch.side_effect = [
            _verdict_parse(), None,
            _tool_parse(), None,
            _verdict_parse(), None, None,
        ]

        service = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=10,
            prompt_renderer=FakeContextPromptRenderer(),
        )
        result = service.run(_command(_StubToolExecution()))
        assert result.llm_verdict == "approved"
        assert mock_chat_port.send.call_count == 4

    def test_run_unparseable_exhaustion_preserves_typed_failure(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        mock_chat_port.send.side_effect = ["not json"] * 3
        mock_command_bus.dispatch.side_effect = [
            TurnParseResult(kind=TurnKind.UNPARSEABLE),
            None,
            TurnParseResult(kind=TurnKind.UNPARSEABLE),
            None,
            TurnParseResult(kind=TurnKind.UNPARSEABLE),
            None,
        ]

        service = _agent_service(
            chat_port=mock_chat_port,
            command_bus=mock_command_bus,
            max_turns=10,
            max_unparseable_responses=3,
            prompt_renderer=FakeContextPromptRenderer(),
        )

        with pytest.raises(
            UnparseableReviewResponseError, match="unparseable response"
        ):
            service.run(_command(_StubToolExecution()))

        assert mock_chat_port.send.call_count == 3

    def test_run_tool_call_then_verd(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        tool_execution = MagicMock()
        tool_execution.execute_tool.return_value = ToolResult(
            status="success", data={"ok": True}
        )
        mock_chat_port.send.side_effect = [
            "tool_call", None, _verdict_parse(),
        ]
        mock_command_bus.dispatch.side_effect = [
            _tool_parse(),
            None,
            _verdict_parse(),
            None,
            None,
        ]

        service = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=10,
            prompt_renderer=FakeContextPromptRenderer(),
        )
        result = service.run(_command(tool_execution))

        assert result.llm_verdict == "approved"

    def test_exhaustion_final_request_keeps_tool_result_evidence(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        tool_execution = MagicMock()
        tool_execution.execute_tool.return_value = ToolResult(
            status="success", data={"path": "first.py", "content": "observed"}
        )
        mock_chat_port.send.side_effect = ["tool_call", None, "verdict"]
        mock_command_bus.dispatch.side_effect = [
            _tool_parse(),
            None,
            _verdict_parse(),
            None,
            None,
        ]

        service = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=2,
            prompt_renderer=FakeContextPromptRenderer(),
            guardrail_scaling=GuardrailScalingConfig(
                min_turns_base=0,
                min_turns_per_file=0,
                max_turns_base=2,
                max_turns_per_file=0,
                max_turns_cap=2,
                max_tool_calls_base=1,
                max_tool_calls_per_file=0,
            ),
        )

        command = replace(
            _command(tool_execution),
            subagent_role="engineer",
        )
        result = service.run(command)

        assert result.llm_verdict == "approved"
        assert mock_chat_port.send.call_args_list[-1].kwargs["session_id"] == (
            "test-session:phase:phase:role:engineer"
        )
        final_messages = mock_chat_port.send.call_args_list[-1].args[0]
        assert any(
            message.tool_result is not None
            and message.tool_result.data["path"] == "first.py"
            for message in final_messages
        )

    def test_run_max_turns_exhausted(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        tool_execution = MagicMock()
        tool_execution.execute_tool.return_value = ToolResult(
            status="success", data={"ok": True}
        )
        service = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=2,
            prompt_renderer=FakeContextPromptRenderer(),
        )
        command = _command(tool_execution)
    
        try:
            service.run(command)
            assert False, "Expected LlmUnavailableError"
        except LlmUnavailableError as e:
            assert "max turns" in str(e).lower() or "exceeded" in str(e).lower()

    def test_fifteen_file_phase_stops_at_scaled_turn_cap(
        self, mock_chat_port, mock_command_bus, tmp_path,
    ) -> None:
        changed_files = [f"file_{index}.py" for index in range(15)]
        for file_name in changed_files:
            (tmp_path / file_name).write_text("value = True\n")
        tool_execution = MagicMock()
        tool_execution.execute_tool.return_value = ToolResult(
            status="success", data={"ok": True}
        )
        mock_chat_port.send.side_effect = ["tool_call"] * 30
        mock_command_bus.dispatch.side_effect = cycle(
            [
                TurnParseResult(
                    kind=TurnKind.TOOL_CALL,
                    tool_call=ToolCall(
                        tool_name="read_file",
                        arguments={"file": file_name},
                    ),
                )
                for file_name in changed_files
            ]
        )
        command = RunAgentConversationCommand(
            system_prompt="Review the changes.",
            repo_path=tmp_path,
            changed_files=changed_files,
            tool_execution=tool_execution,
            phase_name="phase",
            review_session="test-session",
            model="test-model",
        )
        service = _agent_service(
            chat_port=mock_chat_port,
            command_bus=mock_command_bus,
            max_turns=100,
            prompt_renderer=FakeContextPromptRenderer(),
            guardrail_scaling=GuardrailScalingConfig(),
        )

        with pytest.raises(MaxTurnsExceededError) as error:
            service.run(command)

        assert error.value.partial_metrics[0] == 20
        assert mock_chat_port.send.call_count == 22

    def test_build_phase_result_with_items(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        parsed = TurnParseResult(
            kind=TurnKind.VERDICT,
            raw_items=[
                {"description": "issue", "file": "src/a.py", "line": "10", "current_code": "x"},
            ],
            metadata={
                "verdict": "approved",
                "reason": "LGTM",
                "summary": "No blocking issue",
                "items": [],
                "suggestions": [],
                "praise": [],
            },
        )
        service = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=10,
            prompt_renderer=FakeContextPromptRenderer(),
        )
        # Mock ReviewFindingFactory.create
        original_create = ReviewFindingFactory.create
        ReviewFindingFactory.create = lambda *a, **kw: ([], [])
        try:
            result = service._build_phase_result(parsed, Path("/tmp"), ["src/a.py"])
            assert result.items == []
        finally:
            ReviewFindingFactory.create = original_create
    def test_build_phase_result_rejects_incomplete_review_metadata(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        parsed = TurnParseResult(
            kind=TurnKind.VERDICT,
            raw_items=[],
            metadata={"verdict": "approved", "reason": "LGTM"},
        )
        service = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=10,
            prompt_renderer=FakeContextPromptRenderer(),
        )

        with pytest.raises(ReviewVerdictError):
            service._build_phase_result(parsed, Path("/tmp"), [])

    def test_build_phase_result_does_not_demote_rejected_items_to_suggestions(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        """Rejected raw items stay out of suggestions; only explicit LLM suggestions pass through."""
        parsed = TurnParseResult(
            kind=TurnKind.VERDICT,
            raw_items=[
                {"description": "rejected issue", "file": "src/a.py", "line": "10", "current_code": "x"},
            ],
            metadata={
                "verdict": "approved",
                "reason": "LGTM",
                "summary": "No blocking issue",
                "suggestions": [{"description": "real suggestion"}],
                "praise": [],
            },
        )
        service = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=10,
            prompt_renderer=FakeContextPromptRenderer(),
        )
        original_create = ReviewFindingFactory.create
        ReviewFindingFactory.create = lambda *a, **kw: ([], [])
        try:
            result = service._build_phase_result(
                parsed, Path("/tmp"), ["src/a.py"]
            )
            assert [s["description"] for s in result.llm_suggestions] == [
                "real suggestion"
            ]
        finally:
            ReviewFindingFactory.create = original_create

    def test_publish_dispatches_event(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        service = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=10,
            prompt_renderer=FakeContextPromptRenderer(),
        )
        service._publish("test_event")
        mock_command_bus.dispatch.assert_called_once()

    def test_log_conversation_with_logger_port(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        logger = FakeLogger()
        conversation_logger = MagicMock()
        conversation_logger.log_conversation.side_effect = RuntimeError("disk full")
        service = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            conversation_logger=conversation_logger,
            logger=logger,
            max_turns=10,
            prompt_renderer=FakeContextPromptRenderer(),
        )
        phase_result = PhaseResult(
            items=[],
            llm_verdict="approved",
            llm_reason="LGTM",
            llm_summary="none",
            llm_suggestions=[],
            llm_praise=[],
        )
        service._log_conversation(
            "test_phase", [ConversationMessage(role="user", content="test")], 1,
            phase_result, repo_path=Path("/repos/owner_repo_42"),
        )
        assert (
            "warning",
            "Failed to log conversation for phase test_phase: disk full",
        ) in logger.calls

    def test_repeated_tool_call_is_refused_and_reprompted(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        """A repeated exact tool call is refused and does not execute again."""
        tool_execution = MagicMock()
        tool_execution.execute_tool.return_value = ToolResult(
            status="success", data={"ok": True}
        )
        repeated = ToolCall(
            tool_name="read_file", arguments={"file": "src/a.py"}
        )
        repeated_parse = TurnParseResult(
            kind=TurnKind.TOOL_CALL, tool_call=repeated,
        )
        mock_chat_port.send.side_effect = [
            "first", "second", "third",
        ]
        mock_command_bus.dispatch.side_effect = [
            repeated_parse,
            None,
            repeated_parse,
            None,
            _verdict_parse(),
            None,
            None,
        ]

        service = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=10,
            prompt_renderer=FakeContextPromptRenderer(),
        )
        result = service.run(_command(tool_execution))

        assert result.llm_verdict == "approved"
        # Duplicate call never reaches the executor
        assert tool_execution.execute_tool.call_count == 1
        refusal_seen = any(
            "You already ran that exact tool call" in message.content
            for call in mock_chat_port.send.call_args_list
            for message in call[0][0]
        )
        assert refusal_seen

    def test_repeated_tool_call_streak_aborts_without_progress(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        """A repeated-call loop stops after three calls without progress."""
        tool_execution = MagicMock()
        tool_execution.execute_tool.return_value = ToolResult(
            status="success", data={"path": "src/a.py"}
        )
        repeated = ToolCall(
            tool_name="read_file", arguments={"file": "src/a.py"}
        )
        repeated_parse = TurnParseResult(
            kind=TurnKind.TOOL_CALL, tool_call=repeated,
        )
        mock_chat_port.send.side_effect = [
            "first", "second", "third", "fourth",
        ]
        mock_command_bus.dispatch.side_effect = [
            repeated_parse, None,
            repeated_parse, None,
            repeated_parse, None,
            repeated_parse, None,
        ]

        service = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=30,
            prompt_renderer=FakeContextPromptRenderer(),
        )

        with pytest.raises(ReviewBudgetExhaustedError, match="no progress"):
            service.run(_command(tool_execution))

        assert tool_execution.execute_tool.call_count == 1

    def test_large_review_replays_repeated_read_file_calls(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        tool_execution = MagicMock()
        tool_execution.execute_tool.return_value = ToolResult(
            status="success", data={"path": "src/a.py"}
        )
        repeated = ToolCall(
            tool_name="read_file", arguments={"file": "src/a.py"}
        )
        repeated_parse = TurnParseResult(
            kind=TurnKind.TOOL_CALL, tool_call=repeated,
        )
        mock_chat_port.send.side_effect = [
            "first", "second", "third", "fourth", "verdict",
        ]
        mock_command_bus.dispatch.side_effect = [
            repeated_parse, None,
            repeated_parse, None,
            repeated_parse, None,
            repeated_parse, None,
            _verdict_parse(), None, None,
        ]
        command = RunAgentConversationCommand(
            system_prompt="Review the changes.",
            repo_path=Path("/repos/owner_repo_42"),
            changed_files=["src/a.py", "src/b.py"],
            coverage_files=(),
            tool_execution=tool_execution,
            phase_name="phase",
            review_session="test-session",
            model="test-model",
        )

        result = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=10,
            prompt_renderer=FakeContextPromptRenderer(),
        ).run(command)

        assert result.llm_verdict == "approved"
        assert tool_execution.execute_tool.call_count == 3

    def test_turn_exhaustion_accepts_tool_free_final_verdict(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        tool_execution = MagicMock()
        tool_execution.execute_tool.return_value = ToolResult(
            status="success", data={"ok": True}
        )
        tool_parse = TurnParseResult(
            kind=TurnKind.TOOL_CALL,
            tool_call=ToolCall(
                tool_name="read_file", arguments={"file": "src/a.py"}
            ),
        )
        mock_chat_port.send.side_effect = (
            [f"tool-{index}" for index in range(5)]
            + ["final-verdict"]
        )
        mock_command_bus.dispatch.side_effect = (
            [item for _ in range(5) for item in (tool_parse, None)]
            + [_verdict_parse(), None, None]
        )
        command = RunAgentConversationCommand(
            system_prompt="Review the changes.",
            repo_path=Path.cwd(),
            changed_files=[
                "src/pr_auto_reviewer/__init__.py",
                "src/pr_auto_reviewer/__main__.py",
            ],
            coverage_files=(),
            tool_execution=tool_execution,
            phase_name="phase",
            review_session="test-session",
            model="test-model",
        )

        result = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=1,
            prompt_renderer=FakeContextPromptRenderer(),
        ).run(command)
        assert result.llm_verdict == "approved"

    def test_exhaustion_autofills_coverage_before_final_verdict(
        self, mock_chat_port, mock_command_bus, tmp_path, monkeypatch,
    ) -> None:
        first_file = tmp_path / "first.py"
        second_file = tmp_path / "second.py"
        first_file.write_text("first = True\n")
        second_file.write_text("second = True\n")
        tool_execution = MagicMock()
        tool_execution.execute_tool.side_effect = (
            lambda tool_call: ToolResult(
                status="ok",
                data={
                    "path": (
                        tool_call.arguments.get("file", "")
                        or "search-result"
                    ),
                },
            )
        )
        initial_tool = TurnParseResult(
            kind=TurnKind.TOOL_CALL,
            tool_call=ToolCall(
                tool_name="search_codebase",
                arguments={"query": "first"},
            ),
        )

        def dispatch(command):
            if not isinstance(command, ParseReviewTurnCommand):
                return None
            if command.content == "initial-tool":
                return initial_tool
            if command.content == "final-verdict":
                return _verdict_parse()
            return None

        mock_command_bus.dispatch.side_effect = dispatch
        mock_chat_port.send.side_effect = ["initial-tool", "final-verdict"]
        service = _agent_service(
            chat_port=mock_chat_port,
            command_bus=mock_command_bus,
            max_turns=1,
            prompt_renderer=FakeContextPromptRenderer(),
        )
        monkeypatch.setattr(
            service,
            "_guardrails_for_files",
            lambda repo_path, changed_files: ConversationGuardrails(
                max_turns=1,
                max_tool_calls=3,
            ),
        )
        command = RunAgentConversationCommand(
            system_prompt="Review the changes.",
            repo_path=tmp_path,
            changed_files=["first.py", "second.py"],
            tool_execution=tool_execution,
            phase_name="phase",
            review_session="test-session",
            model="test-model",
        )

        result = service.run(command)

        assert result.llm_verdict == "approved"
        assert result.read_file_paths == ("first.py", "second.py")
        assert tool_execution.execute_tool.call_count == 3



    def test_exhaustion_without_full_coverage_rejects_final_verdict(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        import itertools

        from pr_auto_reviewer.domain.messages.commands.parse_review_turn_command import (
            ParseReviewTurnCommand,
        )

        tool_execution = MagicMock()
        tool_execution.execute_tool.return_value = ToolResult(
            status="success", data={"ok": True}
        )
        probe_counter = itertools.count()

        def fake_dispatch(command):
            if isinstance(command, ParseReviewTurnCommand):
                if command.content == "final-verdict":
                    return _verdict_parse()
                return TurnParseResult(
                    kind=TurnKind.TOOL_CALL,
                    tool_call=ToolCall(
                        tool_name="search_codebase",
                        arguments={"query": f"term-{next(probe_counter)}"},
                    ),
                )
            return None

        final_requests: list[str] = []

        def fake_send(messages, *, purpose, session_id):
            del purpose, session_id
            if "final review verdict" in messages[-1].content:
                final_requests.append(messages[-1].content)
                return "final-verdict"
            return "tool"

        mock_command_bus.dispatch.side_effect = fake_dispatch
        mock_chat_port.send.side_effect = fake_send
        command = RunAgentConversationCommand(
            system_prompt="Review the changes.",
            repo_path=Path.cwd(),
            changed_files=[
                "src/pr_auto_reviewer/__init__.py",
                "src/pr_auto_reviewer/__main__.py",
            ],
            tool_execution=tool_execution,
            phase_name="phase",
            review_session="test-session",
            model="test-model",
        )

        with pytest.raises(MaxTurnsExceededError):
            _agent_service(
                chat_port=mock_chat_port, command_bus=mock_command_bus,
                max_turns=1,
                prompt_renderer=FakeContextPromptRenderer(),
            ).run(command)

        assert not final_requests

    def test_verdict_nudged_once_after_tool_budget(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        """At the tool budget the model is nudged to conclude, once."""
        tool_execution = MagicMock()
        tool_execution.execute_tool.return_value = ToolResult(
            status="success", data={"ok": True}
        )
        service = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=30,
            prompt_renderer=FakeContextPromptRenderer(),
        )
        tool_parses = [
            TurnParseResult(
                kind=TurnKind.TOOL_CALL,
                tool_call=ToolCall(
                    tool_name="read_file",
                    arguments={"file": f"src/file_{i}.py"},
                ),
            )
            for i in range(6)
        ]
        sends = [f"tool-{i}" for i in range(6)] + ["verdict"]
        mock_chat_port.send.side_effect = sends
        mock_command_bus.dispatch.side_effect = (
            [item for tp in tool_parses for item in (tp, None)]
            + [_verdict_parse(), None, None]
        )

        result = service.run(_command(tool_execution))

        assert result.llm_verdict == "approved"
        assert tool_execution.execute_tool.call_count == 6
        final_messages = mock_chat_port.send.call_args_list[-1][0][0]
        nudge_count = sum(
            "You have explored enough. Conclude now" in message.content
            for message in final_messages
        )
        assert nudge_count == 1
        assert all(
            call.kwargs.get("structured_output", False) is False
            for call in mock_chat_port.send.call_args_list
        )

    def test_tool_calls_after_budget_nudge_abort_without_execution(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        tool_execution = MagicMock()
        tool_execution.execute_tool.return_value = ToolResult(
            status="ok", data={"path": "src/file.py"},
        )
        tool_parses = [
            TurnParseResult(
                kind=TurnKind.TOOL_CALL,
                tool_call=ToolCall(
                    tool_name="search_codebase",
                    arguments={"query": f"term-{index}"},
                ),
            )
            for index in range(9)
        ]
        mock_chat_port.send.side_effect = [f"tool-{index}" for index in range(9)]
        mock_command_bus.dispatch.side_effect = [
            item for parse in tool_parses for item in (parse, None)
        ]

        with pytest.raises(
            MaxTurnsExceededError,
            match="without a verdict",
        ):
            _agent_service(
                chat_port=mock_chat_port,
                command_bus=mock_command_bus,
                max_turns=30,
                prompt_renderer=FakeContextPromptRenderer(),
            ).run(_command(tool_execution))

        assert tool_execution.execute_tool.call_count == 6
    def test_partial_coverage_autofill_stops_at_remaining_tool_budget(
        self, mock_chat_port, mock_command_bus, tmp_path,
    ) -> None:
        first_file = tmp_path / "first.py"
        second_file = tmp_path / "second.py"
        first_file.write_text("first = True\n")
        second_file.write_text("second = True\n")
        tool_execution = MagicMock()
        tool_execution.execute_tool.return_value = ToolResult(
            status="error", data=None, error="read failed",
        )
        search_parses = [
            TurnParseResult(
                kind=TurnKind.TOOL_CALL,
                tool_call=ToolCall(
                    tool_name="search_codebase",
                    arguments={"query": f"term-{index}"},
                ),
            )
            for index in range(6)
        ]
        post_demand_tool = TurnParseResult(
            kind=TurnKind.TOOL_CALL,
            tool_call=ToolCall(
                tool_name="read_file",
                arguments={"file": "third.py"},
            ),
        )
        ignored_tool = TurnParseResult(
            kind=TurnKind.TOOL_CALL,
            tool_call=ToolCall(
                tool_name="search_codebase",
                arguments={"query": "ignored"},
            ),
        )
        command = RunAgentConversationCommand(
            system_prompt="Review the changes.",
            repo_path=tmp_path,
            changed_files=["first.py", "second.py"],
            coverage_files=("first.py", "second.py"),
            tool_execution=tool_execution,
            phase_name="phase",
            review_session="test-session",
            model="test-model",
        )
        mock_chat_port.send.side_effect = [
            *[f"search-{index}" for index in range(6)],
            "first-verdict",
            "post-demand-tool",
            "ignored-tool",
            "fallback-verdict",
        ]
        fallback_parse = TurnParseResult(
            kind=TurnKind.VERDICT,
            raw_items=[],
            metadata={
                "verdict": "changes_requested",
                "reason": "Grounded partial review",
                "summary": "Coverage remained incomplete",
                "suggestions": [],
                "praise": [],
            },
        )
        parsed_results = iter([
            *search_parses,
            _verdict_parse(),
            post_demand_tool,
            ignored_tool,
            fallback_parse,
        ])
        mock_command_bus.dispatch.side_effect = (
            lambda command: (
                next(parsed_results)
                if isinstance(command, ParseReviewTurnCommand)
                else None
            )
        )

        result = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=10,
            prompt_renderer=FakeContextPromptRenderer(),
        ).run(command)

        assert result.llm_verdict == "changes_requested"
        assert result.unread_changed_files == ("first.py", "second.py")

        assert tool_execution.execute_tool.call_count == 9
        assert (
            tool_execution.execute_tool.call_args_list[-1].args[0].tool_name
            == "read_file"
        )



    def test_praise_and_suggestions_preserved_when_explore_before_verdict_reprompts(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        """Praise and suggestions from an early verdict turn survive after forced exploration."""
        tool_execution = MagicMock()
        tool_execution.execute_tool.return_value = ToolResult(
            status="ok", data={"content": "file content"},
        )
        service = _agent_service(
            chat_port=mock_chat_port, command_bus=mock_command_bus,
            max_turns=6,
            prompt_renderer=FakeContextPromptRenderer(),
        )
        early_verdict = TurnParseResult(
            raw_items=[],
            kind=TurnKind.VERDICT,
            metadata={
                "verdict": "approved",
                "reason": "Explicit review reason",
                "summary": "Explicit review summary",
                "items": [],
                "praise": [{"file": "src/a.py", "description": "Good structure"}],
                "suggestions": [{"file": "src/a.py", "description": "Add docstrings"}],
            },
        )
        tool_parse = TurnParseResult(
            kind=TurnKind.TOOL_CALL,
            tool_call=ToolCall(
                tool_name="read_file",
                arguments={"file": "src/a.py"},
            ),
        )
        final_verdict = TurnParseResult(
            raw_items=[],
            kind=TurnKind.VERDICT,
            metadata={
                "verdict": "approved",
                "reason": "Explicit review reason",
                "summary": "Explicit review summary",
                "items": [],
                "praise": [],
                "suggestions": [],
            },
        )
        mock_chat_port.send.side_effect = [
            "verdict-early", "tool-call", "verdict-final",
        ]
        mock_command_bus.dispatch.side_effect = [
            early_verdict, None,
            tool_parse, None,
            final_verdict, None, None,
        ]

        result = service.run(_command(tool_execution))

        assert result.llm_verdict == "approved"
        assert len(result.llm_praise) == 1
        assert result.llm_praise[0]["description"] == "Good structure"
        assert len(result.llm_suggestions) == 1
        assert result.llm_suggestions[0]["description"] == "Add docstrings"

    def test_dedicated_suggestions_and_praise_turn_populates_phase_result(
        self, mock_chat_port, mock_command_bus,
    ) -> None:
        """Dedicated turn following an accepted verdict populates suggestions and praise."""
        tool_execution = MagicMock()
        tool_execution.execute_tool.return_value = ToolResult(
            status="success", data={"ok": True}
        )
        service = _agent_service(
            chat_port=mock_chat_port,
            command_bus=mock_command_bus,
            max_turns=6,
            prompt_renderer=FakeContextPromptRenderer(),
        )
        tool_parse = TurnParseResult(
            kind=TurnKind.TOOL_CALL,
            tool_call=ToolCall(
                tool_name="read_file",
                arguments={"file": "src/a.py"},
            ),
        )
        verdict_parse = TurnParseResult(
            kind=TurnKind.VERDICT,
            raw_items=[],
            metadata={
                "verdict": "approved",
                "reason": "Clean code",
                "summary": "Looks good",
                "praise": [],
                "suggestions": [],
            },
        )
        suggestions_praise_parse = TurnParseResult(
            kind=TurnKind.VERDICT,
            raw_items=[],
            metadata={
                "praise": [{"file": "src/a.py", "description": "Excellent error handling"}],
                "suggestions": [{"file": "src/a.py", "description": "Reduce method complexity by composing validator class"}],
            },
        )
        mock_chat_port.send.side_effect = [
            "tool-call", "verdict", "suggestions-and-praise",
        ]
        mock_command_bus.dispatch.side_effect = [
            tool_parse, None,
            verdict_parse, None,
            suggestions_praise_parse,
            None,
        ]

        result = service.run(_command(tool_execution))

        assert result.llm_verdict == "approved"
        assert len(result.llm_praise) == 1
        assert result.llm_praise[0]["description"] == "Excellent error handling"
        assert len(result.llm_suggestions) == 1
        assert "composing validator class" in result.llm_suggestions[0]["description"]
        # Verify prompt for suggestions & praise was sent
        sent_prompts = [
            msg.content
            for call in mock_chat_port.send.call_args_list
            for msg in call[0][0]
        ]
        assert any("architectural style" in prompt for prompt in sent_prompts)

