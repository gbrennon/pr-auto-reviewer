"""Publish verifier exchanges through the application command bus."""

from __future__ import annotations

from pathlib import Path

from pr_auto_reviewer.application.ports.outbound.command_bus_port import CommandBusPort
from pr_auto_reviewer.application.services.pr_identifier_service import (
    PRIdentifierService,
)
from pr_auto_reviewer.domain.messages.events.agent_exchange_event import (
    AgentExchangeEvent,
)
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.sub_agent_role import SubAgentRole


class VerificationExchangePublisher:
    """Emit verifier transcripts and synthetic-filter audit exchanges."""

    def __init__(self, command_bus: CommandBusPort | None) -> None:
        self._command_bus = command_bus

    def publish(
        self,
        repo_path: Path,
        review_session: str,
        transcript: list[ConversationMessage],
    ) -> None:
        """Publish one completed verifier transcript when a bus is configured."""
        if self._command_bus is None:
            return
        self._command_bus.dispatch(AgentExchangeEvent(
            role=SubAgentRole.VERIFIER,
            phase_name="Verify Findings",
            pr_identifier_service=PRIdentifierService.derive(repo_path),
            review_session=review_session,
            messages=transcript,
        ))

    def publish_empty(
        self,
        repo_path: Path,
        review_session: str,
        finding_count: int,
    ) -> None:
        """Publish the audit transcript for a fully filtered finding batch."""
        message = ConversationMessage(
            role="assistant",
            content=(
                '{"results": [], "note": "All '
                f"{finding_count} findings were dropped by the mechanical "
                'synthetic-finding filter before verification."}'
            ),
        )
        self.publish(repo_path, review_session, [message])
