"""Adapt domain agent commands to the primitive inbound conversation port."""

from pr_auto_reviewer.application.ports.outbound.agent_conversation_command_runner_port import (
    AgentConversationCommandRunnerPort,
)
from pr_auto_reviewer.domain.messages.commands.run_agent_conversation_command import (
    RunAgentConversationCommand,
)
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult


class RunAgentConversationCommandAdapter:
    """Keep command-bus tool executors on the internal runner seam."""

    def __init__(self, runner: AgentConversationCommandRunnerPort) -> None:
        self._runner = runner

    def execute(self, command: RunAgentConversationCommand) -> PhaseResult:
        """Dispatch the unchanged domain command to the internal runner."""
        return self._runner.run(command)
