"""Immutable dependencies for finding verification."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pr_auto_reviewer.application.ports.outbound.agent_chat_port import AgentChatPort
from pr_auto_reviewer.application.ports.outbound.command_bus_port import CommandBusPort
from pr_auto_reviewer.application.ports.outbound.conversation_prompt_renderer_port import (
    ConversationPromptRendererPort,
)
from pr_auto_reviewer.domain.ports.logger_port import LoggerPort
from pr_auto_reviewer.domain.value_objects.guardrail_scaling_config import (
    GuardrailScalingConfig,
)

_VERIFY_MAX_TURNS = 5


@dataclass(frozen=True)
class FindingVerifierDependencies:
    """Ports and configuration required by one finding-verification facade."""

    chat_port: AgentChatPort
    verify_prompt: str
    tool_factory: Callable[[Path, list[str], str], Any]
    prompt_renderer: ConversationPromptRendererPort
    logger: LoggerPort
    command_bus: CommandBusPort | None = None
    max_turns: int = _VERIFY_MAX_TURNS
    guardrail_scaling: GuardrailScalingConfig = field(
        default_factory=GuardrailScalingConfig,
    )
