"""Immutable dependencies for the agent conversation facade."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pr_auto_reviewer.application.ports.outbound.agent_chat_port import AgentChatPort
from pr_auto_reviewer.application.ports.outbound.command_bus_port import CommandBusPort
from pr_auto_reviewer.application.ports.outbound.conversation_logger_port import (
    ConversationLoggerPort,
)
from pr_auto_reviewer.application.ports.outbound.conversation_prompt_renderer_port import (
    ConversationPromptRendererPort,
)
from pr_auto_reviewer.application.ports.outbound.phase_turn_observer_port import (
    PhaseTurnObserverPort,
)
from pr_auto_reviewer.application.ports.outbound.tool_execution_factory_port import (
    ToolExecutionFactoryPort,
)
from pr_auto_reviewer.application.services.review_execution_control_service import (
    ReviewExecutionControlService,
)
from pr_auto_reviewer.application.services.review_timing_controller import (
    ReviewTimingController,
)
from pr_auto_reviewer.domain.ports.logger_port import LoggerPort
from pr_auto_reviewer.domain.value_objects.conversation_guardrails import (
    ConversationGuardrails,
)
from pr_auto_reviewer.domain.value_objects.guardrail_scaling_config import (
    GuardrailScalingConfig,
)


@dataclass(frozen=True)
class AgentConversationDependencies:
    """Ports and guardrail limits needed for one conversation facade."""

    chat_port: AgentChatPort
    command_bus: CommandBusPort
    prompt_renderer: ConversationPromptRendererPort
    logger: LoggerPort
    conversation_logger: ConversationLoggerPort | Any | None = None
    tool_execution_factory: ToolExecutionFactoryPort | None = None
    max_turns: int = 10
    max_empty_responses: int = 3
    max_unparseable_responses: int = 3
    turn_observer: PhaseTurnObserverPort | None = None
    max_advisor_blocks: int = 2
    guardrail_scaling: GuardrailScalingConfig = field(
        default_factory=GuardrailScalingConfig,
    )
    timing_controller: ReviewTimingController | None = None
    execution_control_service: ReviewExecutionControlService | None = None

    def build_guardrails(self) -> ConversationGuardrails:
        """Build immutable base guardrails for one conversation."""
        return ConversationGuardrails(
            max_turns=self.max_turns,
            max_empty_responses=self.max_empty_responses,
            max_unparseable_responses=self.max_unparseable_responses,
        )
