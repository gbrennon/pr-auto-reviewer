"""Internal runner seam for command-bus agent conversations."""

from typing import Protocol

from pr_auto_reviewer.domain.messages.commands.run_agent_conversation_command import (
    RunAgentConversationCommand,
)
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult


class AgentConversationCommandRunnerPort(Protocol):
    """Run a domain command while retaining its infrastructure tool executor."""

    def run(self, command: RunAgentConversationCommand) -> PhaseResult:
        """Execute the command without serializing its tool dependency."""
        ...
