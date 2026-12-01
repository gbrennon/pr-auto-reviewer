"""RunAgentConversationPort — inbound port for running a single-phase agent conversation."""

from typing import Protocol

from pr_auto_reviewer.application.dtos.requests.run_agent_conversation_request import (
    RunAgentConversationRequest,
)
from pr_auto_reviewer.application.dtos.responses.run_agent_conversation_response import (
    RunAgentConversationResponse,
)


class RunAgentConversationPort(Protocol):
    """Run a single-phase multi-turn agent conversation with tool access."""

    def execute(
        self,
        request: RunAgentConversationRequest,
    ) -> RunAgentConversationResponse:
        ...
