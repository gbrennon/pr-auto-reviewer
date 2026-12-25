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
from pr_auto_reviewer.domain.messages.events.review_phase_started_event import (
    ReviewPhaseStartedEvent,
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
        self._logger.info(
            f"LIFECYCLE event=conversation_exchange role={event.role} "
            f"phase={event.phase_name} review_session={event.review_session or 'unknown'} "
            f"messages={len(event.messages)}"
        )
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

    def log_phase_started(self, event: ReviewPhaseStartedEvent) -> None:
        self._logger.info(
            f"LIFECYCLE event=phase_started phase={event.phase_name} "
            f"index={event.phase_index}/{event.total_phases} agent={event.subagent_role} "
            f"max_turns={event.max_turns}"
        )

    def log_review_turn_parsed(self, event: ReviewTurnParsedEvent) -> None:
        tool_name = (
            event.result.tool_call.tool_name
            if event.result.tool_call is not None
            else "none"
        )
        item_count = len(event.result.raw_items or [])
        self._logger.info(
            f"LIFECYCLE event=turn_completed turn={event.turn_number} "
            f"kind={event.result.kind} tool={tool_name} items={item_count} | "
            f"Turn {event.turn_number} parsed: kind={event.result.kind} items={item_count}"
        )

    def log_conversation_completed(
        self, event: ConversationCompletedEvent
    ) -> None:
        verdict = event.phase_result.llm_verdict or "unknown"
        item_count = len(event.phase_result.items)
        self._logger.info(
            f"LIFECYCLE event=conversation_completed verdict={verdict} items={item_count} | "
            f"Conversation completed: verdict={verdict} items={item_count}"
        )

    def log_phase_completed(self, event: PhaseCompletedEvent) -> None:
        finding_count = len(event.phase_result.items)
        self._logger.info(
            f"LIFECYCLE event=phase_completed phase={event.phase_name} "
            f"findings={finding_count} total_findings={event.total_findings} | "
            f"Phase '{event.phase_name}' complete: {finding_count} findings "
            f"(total: {event.total_findings})"
        )

    def log_findings_aggregated(self, event: FindingsAggregatedEvent) -> None:
        self._logger.info(
            f"Findings aggregated: verdict={event.code_review.verdict.value} "
            f"items={len(event.code_review.items) if event.code_review.items else 0}"
        )
