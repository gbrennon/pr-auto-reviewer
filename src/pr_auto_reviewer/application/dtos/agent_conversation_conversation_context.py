"""Immutable inputs for one agent conversation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pr_auto_reviewer.domain.messages.commands.run_agent_conversation_command import (
    RunAgentConversationCommand,
)
from pr_auto_reviewer.domain.value_objects.conversation_guardrails import (
    ConversationGuardrails,
)

from .agent_conversation_coverage_facts import CoverageFacts


@dataclass(frozen=True)
class ConversationContext:
    """Immutable inputs and initial coverage facts for one conversation."""

    command: RunAgentConversationCommand
    coverage: CoverageFacts
    initial_guardrails: ConversationGuardrails

    @property
    def repo_path(self) -> Path:
        """Return the checked-out repository path."""
        return self.command.repo_path

    @property
    def changed_files(self) -> list[str]:
        """Return changed-file paths used by domain validation."""
        return self.command.changed_files
