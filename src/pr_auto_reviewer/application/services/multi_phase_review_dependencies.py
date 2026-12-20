"""Dependencies for the multi-phase review orchestration modules."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pr_auto_reviewer.application.ports.outbound.agent_chat_port import AgentChatPort
from pr_auto_reviewer.application.ports.outbound.command_bus_port import CommandBusPort
from pr_auto_reviewer.application.ports.outbound.conversation_prompt_renderer_port import (
    ConversationPromptRendererPort,
)
from pr_auto_reviewer.application.ports.outbound.event_bus_port import EventBusPort
from pr_auto_reviewer.application.ports.outbound.next_phase_briefing_port import (
    NextPhaseBriefingPort,
)
from pr_auto_reviewer.application.ports.outbound.phase_assessment_port import (
    PhaseAssessmentPort,
)
from pr_auto_reviewer.domain.ports.logger_port import LoggerPort
from pr_auto_reviewer.domain.value_objects.review_execution_context import (
    ReviewExecutionContext,
)

ToolFactory = Callable[[Path, list[str], str], Any]


@dataclass(frozen=True)
class MultiPhaseReviewDependencies:
    """Immutable dependencies and limits for one orchestration facade."""

    command_bus: CommandBusPort
    tool_factory: ToolFactory
    logger: LoggerPort
    advisor: PhaseAssessmentPort | None = None
    manager: NextPhaseBriefingPort | None = None
    chat_client: AgentChatPort | None = None
    prompt_renderer: ConversationPromptRendererPort | None = None
    max_conversations: int = 48
    max_retries: int = 5
    max_tries: int = 2
    max_feedback_rounds: int = 2
    identifier_filter: Any | None = None
    event_bus: EventBusPort | None = None

    def context_for(self, command: Any, identifier: str) -> ReviewExecutionContext:
        """Build an immutable execution context from an inbound command."""
        return ReviewExecutionContext(
            repo_path=command.repo_path,
            changed_files=tuple(command.changed_files),
            model=command.model,
            base_sha=command.base_sha,
            existing_item_ids=command.existing_item_ids,
            pr_identifier_service=identifier,
            review_session=command.review_session,
            execution_control=getattr(command, "execution_control", None),
            prior_items=tuple(getattr(command, "prior_items", ())),
            prior_suggestions=tuple(getattr(command, "prior_suggestions", ())),
        )
