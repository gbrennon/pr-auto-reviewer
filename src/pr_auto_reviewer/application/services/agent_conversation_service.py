"""Inbound facade for one bounded agent conversation."""

from __future__ import annotations

from pathlib import Path

from pr_auto_reviewer.application.dtos.requests.run_agent_conversation_request import (
    RunAgentConversationRequest,
)
from pr_auto_reviewer.application.dtos.responses.run_agent_conversation_response import (
    RunAgentConversationResponse,
)
from pr_auto_reviewer.application.ports.inbound.run_agent_conversation_port import (
    RunAgentConversationPort,
)
from pr_auto_reviewer.application.ports.outbound.agent_conversation_command_runner_port import (
    AgentConversationCommandRunnerPort,
)
from pr_auto_reviewer.application.ports.outbound.run_agent_conversation_dto_mapper_port import (
    RunAgentConversationDtoMapperPort,
)
from pr_auto_reviewer.application.ports.outbound.tool_execution_factory_port import (
    ToolExecutionFactoryPort,
)


class AgentConversationService(RunAgentConversationPort):
    """Map primitive requests to the typed conversation runner."""

    def __init__(
        self,
        runner: AgentConversationCommandRunnerPort,
        tool_execution_factory: ToolExecutionFactoryPort,
        *,
        dto_mapper: RunAgentConversationDtoMapperPort,
    ) -> None:
        self._runner = runner
        self._tool_execution_factory = tool_execution_factory
        self._dto_mapper = dto_mapper

    def execute(self, request: RunAgentConversationRequest) -> RunAgentConversationResponse:
        """Execute a primitive request through the inbound port."""
        tool = self._tool_execution_factory.create(
            Path(request.repo_path), request.changed_files,
        )
        command = self._dto_mapper.to_command(request, tool)
        return self._dto_mapper.to_response(self._runner.run(command))
