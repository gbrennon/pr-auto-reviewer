"""Assess completed review phases through the advisor collaborator port."""

from __future__ import annotations

import dataclasses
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
from pr_auto_reviewer.application.ports.outbound.phase_assessment_port import (
    PhaseAssessmentPort,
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
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.conversation_prompt import (
    ConversationPrompt,
)
from pr_auto_reviewer.domain.value_objects.conversation_purpose import (
    ConversationPurpose,
)
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.review_interaction_context import (
    ReviewInteractionContext,
)
from pr_auto_reviewer.domain.value_objects.review_phase import ReviewPhase
from pr_auto_reviewer.domain.value_objects.sub_agent_grade import SubAgentGrade
from pr_auto_reviewer.domain.value_objects.sub_agent_role import SubAgentRole


class PhaseAssessmentService(PhaseAssessmentPort):
    """Grade a completed phase and publish its advisor exchange."""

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

    def assess(
        self,
        phase: ReviewPhase,
        assignment: str,
        phase_result: PhaseResult,
        interaction: ReviewInteractionContext,
    ) -> AdvisorDirective:
        """Return the advisor's directive for the finished phase."""
        messages = self._build_messages(phase, assignment, phase_result)
        try:
            raw = self._chat_port.send(
                messages,
                purpose=ConversationPurpose.ADVISOR_PHASE,
                session_id=ConversationBudgetSession.for_phase(
                    interaction.review_session,
                    phase.phase_name,
                    SubAgentRole.ADVISOR.value,
                ),
            )
        except LlmUnavailableError:
            raise
        except Exception as exc:
            self._logger.warning(
                f"Advisor grading failed for phase {phase.phase_name}: {exc}"
            )
            raise
        directive = self._cap_unevidenced_grade(
            self._safe_parse_directive(raw, assignment), phase_result,
        )
        self._publish_exchange(AgentExchangeEvent(
            role=SubAgentRole.ADVISOR,
            phase_name=phase.phase_name,
            pr_identifier_service=interaction.pr_identifier_service,
            review_session=interaction.review_session,
            messages=[
                *messages,
                ConversationMessage(role="assistant", content=raw),
            ],
            metadata={
                TranscriptMetadata.GRADE: str(directive.grade),
                TranscriptMetadata.FEEDBACK: directive.feedback,
            },
        ))
        if phase.role is not None and directive.blocks_output:
            self._logger.info(
                "Advisor graded phase "
                f"{phase.phase_name} as F (don't do this!); blocking "
                "output and handing the blocker to the manager"
            )
        return directive

    def _build_messages(
        self,
        phase: ReviewPhase,
        assignment: str,
        phase_result: PhaseResult,
    ) -> list[ConversationMessage]:
        """Compose the completed-phase grading prompt."""
        findings = self._format_findings(phase_result)
        return [
            self._prompt_renderer.render(
                ConversationPrompt.ADVISOR_PHASE_GRADE_SYSTEM,
                {"advisor": AdvisorAgent()},
            ),
            self._prompt_renderer.render(
                ConversationPrompt.ADVISOR_PHASE_GRADE_USER,
                {
                    "assigned_task": self._assigned_task(phase, assignment),
                    "phase_name": phase.phase_name,
                    "phase_verdict": phase_result.llm_verdict or "none",
                    "phase_reason": phase_result.llm_reason or "",
                    "findings": findings,
                    "tool_evidence": self._format_tool_evidence(phase_result),
                },
            ),
        ]

    @staticmethod
    def _assigned_task(phase: ReviewPhase, assignment: str) -> str:
        """Render the manager assignment and the peer role contract."""
        peer = phase.role
        role_text = ""
        if peer is not None:
            role_text = (
                f"Peer role: {peer.role}.\n"
                f"Responsibility: {peer.responsibility}\n"
                f"Behavior: {peer.behavior}\n"
                f"Interaction: {peer.interaction}"
            )
        assignment_text = assignment.strip() or "(no explicit assignment)"
        return (
            f"The task the manager assigned:\n{assignment_text}\n\n"
            f"{role_text}"
        ).strip()

    @staticmethod
    def _format_findings(phase_result: PhaseResult) -> str:
        """Format reported findings as concise prompt evidence."""
        return "\n".join(
            f"- {item.file_path or '?'}: {item.description}"
            for item in phase_result.items
        ) or "(no findings reported)"

    @staticmethod
    def _format_tool_evidence(phase_result: PhaseResult) -> str:
        """Format tool-use evidence as a concise summary string."""
        actions = ", ".join(phase_result.tool_actions) or "(none)"
        return (
            f"turns: {phase_result.turn_count}, "
            f"read_file: {phase_result.read_file_calls}, "
            f"run_snippet: {phase_result.run_snippet_calls}, "
            f"tool_actions: {actions}"
        )

    def _cap_unevidenced_grade(
        self, directive: AdvisorDirective, phase_result: PhaseResult,
    ) -> AdvisorDirective:
        """Demote top grades that lack run-snippet evidence."""
        grade = directive.grade
        if grade not in (SubAgentGrade.IMPRESSIVE, SubAgentGrade.AMAZING):
            return directive
        if phase_result.run_snippet_calls > 0:
            return directive
        self._logger.info(
            f"Publish-grade cap: demoting {grade.value} → okok "
            f"(zero run_snippet calls; {phase_result.read_file_calls} read_file calls)"
        )
        return dataclasses.replace(directive, grade=SubAgentGrade.OKOK)

    def _publish_exchange(self, event: AgentExchangeEvent) -> None:
        """Emit a finished grading exchange for the transcript log."""
        if self._command_bus is None:
            return
        self._command_bus.dispatch(event)

    def _safe_parse_directive(
        self,
        raw: str,
        assignment: str,
    ) -> AdvisorDirective:
        """Convert malformed advisor output into a manager correction request."""
        try:
            return self._parse_directive(raw)
        except LlmResponseMalformedError:
            self._logger.warning(
                "Advisor returned malformed grading output; treating it as a "
                "blocked grade and asking the manager to correct the phase"
            )
            return AdvisorDirective(
                grade=SubAgentGrade.DONT_DO_THIS,
                feedback=f"Malformed advisor response: {raw}",
                improved_prompt=assignment,
            )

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
