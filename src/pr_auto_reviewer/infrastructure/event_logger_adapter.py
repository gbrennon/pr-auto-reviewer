"""Infrastructure adapter that logs review-domain events."""

from pr_auto_reviewer.application.ports.outbound.conversation_logger_port import (
    ConversationLoggerPort,
    TranscriptMetadata,
)
from pr_auto_reviewer.domain.messages.events.agent_exchange_event import (
    AgentExchangeEvent,
)
from pr_auto_reviewer.domain.messages.events.conversation_completed_event import (
    ConversationCompletedEvent,
)
from pr_auto_reviewer.domain.messages.events.findings_aggregated_event import (
    FindingsAggregatedEvent,
)
from pr_auto_reviewer.domain.messages.events.phase_completed_event import (
    PhaseCompletedEvent,
)
from pr_auto_reviewer.domain.messages.events.review_turn_parsed_event import (
    ReviewTurnParsedEvent,
)
from pr_auto_reviewer.domain.ports.logger_port import LoggerPort


class EventLoggerAdapter:
    """Handle review events through the injected logger and transcript ports."""

    def __init__(
        self,
        logger: LoggerPort,
        conversation_logger: ConversationLoggerPort | None = None,
    ) -> None:
        self._logger = logger
        self._conversation_logger = conversation_logger

    def log_agent_exchange(self, event: AgentExchangeEvent) -> None:
        if self._conversation_logger is not None:
            self._conversation_logger.log_conversation(
                phase_name=event.phase_name,
                pr_identifier_service=event.pr_identifier_service,
                messages=event.messages,
                metadata={
                    **event.metadata,
                    TranscriptMetadata.AGENT_ROLE: event.role,
                },
                review_session=event.review_session,
            )
            return
        self._logger.info(
            f"Agent exchange: role={event.role} phase={event.phase_name} "
            f"messages={len(event.messages)}"
        )

    def log_review_turn_parsed(self, event: ReviewTurnParsedEvent) -> None:
        self._logger.info(
            f"Turn {event.turn_number} parsed: kind={event.result.kind} "
            f"items={len(event.result.raw_items or [])}"
        )

    def log_conversation_completed(
        self, event: ConversationCompletedEvent
    ) -> None:
        self._logger.info(
            f"Conversation completed: "
            f"verdict={event.phase_result.llm_verdict or 'unknown'} "
            f"items={len(event.phase_result.items)}"
        )

    def log_phase_completed(self, event: PhaseCompletedEvent) -> None:
        self._logger.info(
            f"Phase '{event.phase_name}' complete: "
            f"{len(event.phase_result.items)} findings "
            f"(total: {event.total_findings})"
        )

    def log_findings_aggregated(self, event: FindingsAggregatedEvent) -> None:
        self._logger.info(
            f"Findings aggregated: verdict={event.code_review.verdict.value} "
            f"items={len(event.code_review.items) if event.code_review.items else 0}"
        )
