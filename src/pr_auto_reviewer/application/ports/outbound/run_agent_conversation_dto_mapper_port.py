"""Outbound mapping contract for agent-conversation DTOs."""

from typing import Protocol

from pr_auto_reviewer.application.dtos.requests.run_agent_conversation_request import (
    RunAgentConversationRequest,
)
from pr_auto_reviewer.application.dtos.responses.run_agent_conversation_response import (
    RunAgentConversationResponse,
)
from pr_auto_reviewer.application.ports.outbound.tool_execution_port import (
    ToolExecutionPort,
)
from pr_auto_reviewer.domain.messages.commands.run_agent_conversation_command import (
    RunAgentConversationCommand,
)
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult


class RunAgentConversationDtoMapperPort(Protocol):
    """Map primitive conversation requests and results at the application boundary."""

    def to_command(
        self,
        request: RunAgentConversationRequest,
        tool_execution: ToolExecutionPort,
    ) -> RunAgentConversationCommand:
        """Create the domain command for a conversation request."""
        ...

    def to_response(self, result: PhaseResult) -> RunAgentConversationResponse:
        """Create a primitive response from the domain phase result."""
        ...
