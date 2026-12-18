from pathlib import Path
from unittest.mock import MagicMock

import pytest

from pr_auto_reviewer.domain.exceptions.review_budget_exhausted_error import (
    ReviewBudgetExhaustedError,
)
from pr_auto_reviewer.domain.messages.commands.run_agent_conversation_command import (
    RunAgentConversationCommand,
)
from pr_auto_reviewer.domain.value_objects.tool_call import ToolCall
from pr_auto_reviewer.domain.value_objects.tool_result import ToolResult
from pr_auto_reviewer.domain.value_objects.turn_kind import TurnKind
from pr_auto_reviewer.domain.value_objects.turn_parse_result import TurnParseResult
from tests.fakes import FakeConversationPromptRenderer

from ._helpers import _agent_service, _verdict_parse


def test_repeated_read_file_reuses_result_after_replay_limit(
    mock_chat_port, mock_command_bus,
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
        "tool-1", "tool-2", "tool-3", "tool-4",
        "tool-5", "tool-6", "tool-7", "verdict",
    ]
    mock_command_bus.dispatch.side_effect = [
        repeated_parse, None,
        repeated_parse, None,
        repeated_parse, None,
        repeated_parse, None,
        repeated_parse, None,
        repeated_parse, None,
        repeated_parse, None,
        _verdict_parse(), None, None,
    ]
    command = RunAgentConversationCommand(
        system_prompt="Review the changes.",
        repo_path=Path("/repos/owner_repo_42"),
        changed_files=["src/a.py", "src/b.py", "src/c.py"],
        coverage_files=(),
        tool_execution=tool_execution,
        phase_name="phase",
        review_session="test-session",
        model="test-model",
    )

    with pytest.raises(
        ReviewBudgetExhaustedError,
        match="cached repeated tool calls",
    ):
        _agent_service(
            chat_port=mock_chat_port,
            command_bus=mock_command_bus,
            max_turns=10,
            prompt_renderer=FakeConversationPromptRenderer(),
        ).run(command)

    assert tool_execution.execute_tool.call_count == 3
    assert mock_chat_port.send.call_count == 6
