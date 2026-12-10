"""Configuration for scaling conversation guardrails by readable files."""

from __future__ import annotations

from dataclasses import dataclass, replace

from .conversation_guardrails import ConversationGuardrails


@dataclass(frozen=True)
class GuardrailScalingConfig:
    """Shared file-based guardrail scaling parameters."""

    min_turns_base: int = 6
    min_turns_per_file: int = 1
    max_turns_base: int = 12
    max_turns_per_file: int = 2
    max_turns_cap: int = 20
    max_tool_calls_base: int = 8
    max_tool_calls_per_file: int = 1

    def apply(
        self,
        guardrails: ConversationGuardrails,
        readable_file_count: int,
    ) -> ConversationGuardrails:
        """Scale guardrails from the number of readable files."""
        return replace(
            guardrails,
            min_turns=max(
                guardrails.min_turns,
                self.min_turns_base + readable_file_count * self.min_turns_per_file,
            ),
            max_turns=min(
                self.max_turns_cap,
                max(
                    guardrails.max_turns,
                    self.max_turns_base + readable_file_count * self.max_turns_per_file,
                ),
            ),
            max_tool_calls=max(
                guardrails.max_tool_calls,
                self.max_tool_calls_base
                + readable_file_count * self.max_tool_calls_per_file,
            ),
        )
