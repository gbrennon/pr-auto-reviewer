import json
import tempfile
from pathlib import Path

import pytest

from pr_auto_reviewer.domain.exceptions.max_turns_exceeded_error import (
    MaxTurnsExceededError,
)
from pr_auto_reviewer.domain.value_objects.conversation_guardrails import (
    ConversationGuardrails,
)
from pr_auto_reviewer.domain.value_objects.tool_call import ToolCall
from pr_auto_reviewer.domain.value_objects.turn_kind import TurnKind
from pr_auto_reviewer.domain.value_objects.turn_parse_result import TurnParseResult
from tests.fakes import FakeContextPromptRenderer

from ._helpers import _agent_service, _command
from .test_conversation_loop_guardrails import (
    _RecordingToolExecution,
    _ScriptedChatPort,
    _ScriptedCommandBus,
)


class TestConversationExhaustion:
    """Verify exhausted conversations retain tool metadata for diagnosis."""

    def test_preserves_tool_call_and_result_metadata(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        real_mkstemp = tempfile.mkstemp
        monkeypatch.setattr(
            "pr_auto_reviewer.application.services.conversation_runner.tempfile.mkstemp",
            lambda *, prefix, suffix: real_mkstemp(
                prefix=prefix,
                suffix=suffix,
                dir=tmp_path,
            ),
        )
        command_bus = _ScriptedCommandBus({
            "initial-tool": TurnParseResult(
                kind=TurnKind.TOOL_CALL,
                tool_call=ToolCall(
                    tool_name="search_codebase",
                    arguments={"query": "first"},
                ),
            ),
            "final-unparseable": TurnParseResult(kind=TurnKind.UNPARSEABLE),
        })
        runner = _agent_service(
            chat_port=_ScriptedChatPort(
                ["initial-tool", "final-unparseable", "final-unparseable"],
            ),
            command_bus=command_bus,
            max_turns=1,
            prompt_renderer=FakeContextPromptRenderer(),
        )
        monkeypatch.setattr(
            runner,
            "_guardrails_for_files",
            lambda *_: ConversationGuardrails(
                min_turns=0,
                max_turns=1,
                max_tool_calls=1,
            ),
        )

        with pytest.raises(MaxTurnsExceededError) as error:
            runner.run(_command(_RecordingToolExecution()))

        artifact_path = Path(
            str(error.value).split("Full conversation dumped to ", 1)[1],
        )
        try:
            artifact = json.loads(artifact_path.read_text())
            assert any(
                message["tool_call"]
                == {
                    "tool_name": "search_codebase",
                    "arguments": {"query": "first"},
                }
                for message in artifact
            )
            assert any(
                message["tool_result"]
                == {
                    "status": "ok",
                    "data": {"path": "search-result"},
                    "error": None,
                }
                for message in artifact
            )
        finally:
            artifact_path.unlink(missing_ok=True)
