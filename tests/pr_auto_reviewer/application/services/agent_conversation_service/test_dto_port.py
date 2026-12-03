"""Tests for the primitive agent conversation inbound port."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from pr_auto_reviewer.application.dtos.requests.run_agent_conversation_request import (
    RunAgentConversationRequest,
)
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult

from ._helpers import (
    FakeConversationPromptRenderer,
    _agent_facade,
)


class TestAgentConversationDtoPort:
    """Verify DTO requests are mapped through the conversation runner."""

    def test_execute_maps_primitive_request_to_primitive_response(
        self,
        mock_chat_port,
        mock_command_bus,
        tmp_path,
    ) -> None:
        tool = MagicMock()
        factory = MagicMock()
        factory.create.return_value = tool
        service = _agent_facade(
            chat_port=mock_chat_port,
            command_bus=mock_command_bus,
            prompt_renderer=FakeConversationPromptRenderer(),
            tool_execution_factory=factory,
            max_turns=4,
        )
        with patch.object(
            service._runner,
            "run",
            return_value=PhaseResult(
                llm_verdict="approved",
                llm_reason="LGTM",
                llm_summary="Clean review.",
            ),
        ) as run:
            response = service.execute(
                RunAgentConversationRequest(
                    system_prompt="Review the changes.",
                    repo_path=str(tmp_path),
                    changed_files=("src/example.py",),
                    review_session="session",
                    model="test-model",
                    phase_name="phase",
                    coverage_files=(),
                )
            )

        assert response.llm_verdict == "approved"
        assert response.llm_reason == "LGTM"
        assert response.items == ()
        assert response.rejections == ()
        assert response.coverage_gaps == ()
        assert factory.create.call_args.args == (
            tmp_path,
            ("src/example.py",),
        )
        command = run.call_args.args[0]
        assert command.tool_execution is tool
        assert command.changed_files == ["src/example.py"]
        assert all(isinstance(value, str) for value in response.read_file_paths)
