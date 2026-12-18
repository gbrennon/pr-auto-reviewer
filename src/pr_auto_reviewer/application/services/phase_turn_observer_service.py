"""Observe live review turns through the advisor observer port."""

from __future__ import annotations

import json
import re

from pr_auto_reviewer.application.ports.outbound.agent_chat_port import AgentChatPort
from pr_auto_reviewer.application.ports.outbound.command_bus_port import CommandBusPort
from pr_auto_reviewer.application.ports.outbound.conversation_logger_port import (
    TranscriptMetadata,
)
from pr_auto_reviewer.application.ports.outbound.conversation_prompt_renderer_port import (
    ConversationPromptRendererPort,
)
from pr_auto_reviewer.application.ports.outbound.phase_turn_observer_port import (
    PhaseTurnObserverPort,
)
from pr_auto_reviewer.application.services.conversation_budget_session import (
    ConversationBudgetSession,
)
from pr_auto_reviewer.domain.entities.advisor_agent import AdvisorAgent
from pr_auto_reviewer.domain.exceptions.llm_response_malformed_error import (
    LlmResponseMalformedError,
)
from pr_auto_reviewer.domain.exceptions.llm_unavailable_error import (
    LlmUnavailableError,
)
from pr_auto_reviewer.domain.messages.events.agent_exchange_event import (
    AgentExchangeEvent,
)
from pr_auto_reviewer.domain.ports.logger_port import LoggerPort
from pr_auto_reviewer.domain.value_objects.advisor_directive import AdvisorDirective
from pr_auto_reviewer.domain.value_objects.advisor_turn_evidence import (
    AdvisorTurnEvidence,
)
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.conversation_prompt import (
    ConversationPrompt,
)
from pr_auto_reviewer.domain.value_objects.conversation_purpose import (
    ConversationPurpose,
)
from pr_auto_reviewer.domain.value_objects.sub_agent_grade import SubAgentGrade
from pr_auto_reviewer.domain.value_objects.sub_agent_role import SubAgentRole
from pr_auto_reviewer.domain.value_objects.turn_kind import TurnKind


class PhaseTurnObserverService(PhaseTurnObserverPort):
    """Grade structured peer turns and publish advisor observations."""

    _GRADE_KEYS = ("grade",)
    _FEEDBACK_KEYS = ("feedback",)
    _PROMPT_KEYS = ("improved_prompt", "improvedPrompt", "reprompt")

    def __init__(
        self,
        chat_port: AgentChatPort,
        prompt_renderer: ConversationPromptRendererPort,
        logger: LoggerPort,
        command_bus: CommandBusPort | None = None,
    ) -> None:
        self._chat_port = chat_port
        self._prompt_renderer = prompt_renderer
        self._logger = logger
        self._command_bus = command_bus

    def observe(
        self,
        peer_content: str | AdvisorTurnEvidence,
        phase_name: str = "",
        review_session: str = "",
        pr_identifier_service: str = "",
        changed_files: list[str] | None = None,
    ) -> AdvisorDirective:
        """Grade one structured turn, retaining compatibility with raw callers."""
        evidence, session = self._evidence_and_session(
            peer_content,
            phase_name,
            review_session,
            changed_files,
        )
        messages = self._build_turn_messages(evidence)
        budget_session = ConversationBudgetSession.for_phase(
            session,
            evidence.phase_name,
            SubAgentRole.ADVISOR.value,
        )
        try:
            raw = self._chat_port.send(
                messages,
                purpose=ConversationPurpose.ADVISOR_TURN,
                session_id=budget_session,
            )
        except LlmUnavailableError:
            raise
        except Exception as exc:
            self._logger.warning(
                f"Advisor turn observation failed for {evidence.phase_name}: {exc}"
            )
            raise
        directive = self._parse_directive(raw)
        self._publish_exchange(AgentExchangeEvent(
            role=SubAgentRole.ADVISOR,
            phase_name=evidence.phase_name,
            pr_identifier_service=pr_identifier_service,
            review_session=session,
            messages=[
                *messages,
                ConversationMessage(role="assistant", content=raw),
            ],
            metadata={
                TranscriptMetadata.GRADE: str(directive.grade),
                TranscriptMetadata.FEEDBACK: directive.feedback,
            },
        ))
        return directive

    @staticmethod
    def _evidence_and_session(
        peer_content: str | AdvisorTurnEvidence,
        phase_name: str,
        review_session: str,
        changed_files: list[str] | None,
    ) -> tuple[AdvisorTurnEvidence, str]:
        """Normalize structured and legacy observer inputs."""
        if isinstance(peer_content, AdvisorTurnEvidence):
            return peer_content, review_session or phase_name
        changed = ", ".join(changed_files or ())
        tool_path = peer_content if not changed else f"{peer_content}\n{changed}"
        return (
            AdvisorTurnEvidence(
                phase_name=phase_name,
                turn_kind=TurnKind.UNPARSEABLE,
                tool_name="peer_turn",
                tool_path=tool_path,
            ),
            review_session,
        )

    def _build_turn_messages(
        self, evidence: AdvisorTurnEvidence,
    ) -> list[ConversationMessage]:
        """Compose a per-turn grading prompt from structured evidence."""
        return [
            self._prompt_renderer.render(
                ConversationPrompt.ADVISOR_TURN_GRADE_SYSTEM,
                {"advisor": AdvisorAgent()},
            ),
            self._prompt_renderer.render(
                ConversationPrompt.ADVISOR_TURN_GRADE_USER,
                {
                    "phase_name": evidence.phase_name,
                    "turn_kind": evidence.turn_kind.value,
                    "tool_name": evidence.tool_name,
                    "tool_path": evidence.tool_path,
                    "claim_count": evidence.claim_count,
                },
            ),
        ]

    def _publish_exchange(self, event: AgentExchangeEvent) -> None:
        """Emit a finished observation exchange for the transcript log."""
        if self._command_bus is None:
            return
        self._command_bus.dispatch(event)

    def _parse_directive(self, raw: str) -> AdvisorDirective:
        """Parse an advisor JSON reply into a validated directive."""
        cleaned = self._clean_directive(raw)
        payload = self._load_directive_payload(cleaned, raw)
        return self._build_directive(payload, raw)

    @staticmethod
    def _clean_directive(raw: str) -> str:
        """Strip optional Markdown fencing from a raw reply."""
        if not isinstance(raw, str) or not raw.strip():
            raise LlmResponseMalformedError(str(raw))
        cleaned = raw.strip()
        fence = re.search(r"```(?:json)?\s*(.*?)```", cleaned, re.DOTALL)
        if fence:
            return fence.group(1).strip()
        return cleaned

    @staticmethod
    def _load_directive_payload(cleaned: str, raw: str) -> dict:
        """Decode a JSON object or raise the domain parse error."""
        try:
            payload = json.loads(cleaned)
        except (json.JSONDecodeError, TypeError) as exc:
            raise LlmResponseMalformedError(raw) from exc
        if not isinstance(payload, dict):
            raise LlmResponseMalformedError(raw)
        return payload

    def _build_directive(self, payload: dict, raw: str) -> AdvisorDirective:
        """Build a directive from validated reply fields."""
        grade_text = self._first_value(payload, self._GRADE_KEYS)
        if grade_text is None:
            raise LlmResponseMalformedError(raw)
        return AdvisorDirective(
            grade=SubAgentGrade.from_phrase(grade_text),
            feedback=self._first_value(payload, self._FEEDBACK_KEYS) or "",
            improved_prompt=self._first_value(payload, self._PROMPT_KEYS) or "",
        )

    @staticmethod
    def _first_value(payload: dict, keys: tuple[str, ...]) -> str | None:
        """Return the first present string value among *keys*."""
        for key in keys:
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                return value
        return None
