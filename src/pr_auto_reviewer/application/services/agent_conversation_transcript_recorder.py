"""Record agent transcripts and publish conversation events."""

from __future__ import annotations

from typing import Any

from pr_auto_reviewer.application.dtos.agent_conversation_conversation_context import (
    ConversationContext,
)
from pr_auto_reviewer.application.dtos.agent_conversation_loop_state import (
    ConversationLoopState,
)
from pr_auto_reviewer.application.dtos.agent_conversation_transcript_record import (
    TranscriptRecord,
)
from pr_auto_reviewer.application.ports.outbound.command_bus_port import CommandBusPort
from pr_auto_reviewer.application.ports.outbound.conversation_logger_port import (
    TranscriptMetadata,
)
from pr_auto_reviewer.application.services.pr_identifier_service import (
    PRIdentifierService,
)
from pr_auto_reviewer.domain.messages.events.review_turn_parsed_event import (
    ReviewTurnParsedEvent,
)
from pr_auto_reviewer.domain.ports.logger_port import LoggerPort
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.turn_parse_result import TurnParseResult


class ConversationTranscriptRecorder:
    """Log conversation evidence and dispatch parsed/completed events."""

    def __init__(
        self,
        conversation_logger: Any,
        command_bus: CommandBusPort,
        logger: LoggerPort,
    ) -> None:
        self._conversation_logger = conversation_logger
        self._command_bus = command_bus
        self._logger = logger
    def record(
        self,
        context: ConversationContext,
        state: ConversationLoopState,
        phase_result: PhaseResult | None,
    ) -> None:
        """Record debug output and the optional durable transcript."""
        command = context.command
        self.debug(
            command.phase_name,
            state.messages,
            state.guardrails.turn,
            phase_result,
            command.repo_path,
        )
        if self._conversation_logger is None:
            return
        self._log(
            TranscriptRecord(
                phase_name=command.phase_name,
                repo_path=command.repo_path,
                messages=state.messages,
                metadata=self._metadata(
                    phase_result,
                    command.model,
                    state.guardrails.turn,
                ),
                review_session=command.review_session,
            )
        )

    def publish(self, event: Any) -> None:
        """Publish one event through the command bus."""
        self._command_bus.dispatch(event)

    def publish_parsed(self, turn_number: int, result: TurnParseResult) -> None:
        """Publish a parsed-turn event."""
        self.publish(ReviewTurnParsedEvent(turn_number=turn_number, result=result))

    def debug(self, *args: Any, **values: Any) -> None:
        """Emit the full conversation through the injected logger port."""
        phase_name, messages, turns, phase_result = args[:4]
        del values
        verdict = phase_result.llm_verdict if phase_result else "exhausted"
        item_count = len(phase_result.items) if phase_result else 0
        self._logger.debug(
            f"=== Conversation: {phase_name} (turns={turns}, "
            f"verdict={verdict}, items={item_count}) ==="
        )
        for message in messages:
            self._logger.debug(
                f"--- {getattr(message, 'role', 'unknown')} ---\n"
                f"{getattr(message, 'content', '')}"
            )

    def legacy_record(self, *args: Any, **values: Any) -> None:
        """Preserve the former private logging helper for local callers."""
        phase_name, messages, turns, phase_result = args[:4]
        repo_path = values.get("repo_path")
        review_session = values.get("review_session", "")
        model = values.get("model", "")
        self.debug(phase_name, messages, turns, phase_result, repo_path)
        if self._conversation_logger is None:
            return
        self._log(
            TranscriptRecord(
                phase_name=phase_name,
                repo_path=repo_path,
                messages=messages,
                metadata=self._metadata(phase_result, model, turns),
                review_session=review_session,
            )
        )

    def _metadata(
        self,
        phase_result: PhaseResult | None,
        model: str,
        turns: int,
    ) -> dict[str, Any]:
        """Return transcript metadata for a completed or exhausted phase."""
        if phase_result is None:
            skipped = 0
            verdict = "exhausted"
            item_count = 0
            read_paths: list[str] = []
            unread: list[str] = []
        else:
            skipped = len(phase_result.skip_reasons)
            verdict = phase_result.llm_verdict
            item_count = len(phase_result.items) + skipped
            read_paths = list(phase_result.read_file_paths)
            unread = list(phase_result.unread_changed_files)
        return {
            "model": model,
            "turns": turns,
            "verdict": verdict,
            "item_count": item_count,
            "skipped": skipped,
            TranscriptMetadata.READ_FILE_PATHS: read_paths,
            TranscriptMetadata.UNREAD_CHANGED_FILES: unread,
        }

    def _log(self, record: TranscriptRecord) -> None:
        """Write one transcript while isolating logger failures."""
        try:
            self._conversation_logger.log_conversation(
                phase_name=record.phase_name or "unknown",
                pr_identifier_service=PRIdentifierService.derive(record.repo_path),
                messages=record.messages,
                metadata=record.metadata,
                review_session=record.review_session,
            )
        except (KeyError, OSError, RuntimeError, TypeError, ValueError) as error:
            self._logger.warning(
                f"Failed to log conversation for phase {record.phase_name}: {error}"
            )
