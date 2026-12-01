"""PhaseAdvisorService — grades a finished peer phase on the S/A/B/C/D/F scale."""

from __future__ import annotations

import dataclasses
import json
import re

from pr_auto_reviewer.application.dtos.requests.assess_phase_request import (
    AssessPhaseRequest,
)
from pr_auto_reviewer.application.dtos.responses.assess_phase_response import (
    AssessPhaseResponse,
)
from pr_auto_reviewer.application.ports.inbound.assess_phase_port import (
    AssessPhasePort,
)
from pr_auto_reviewer.application.ports.outbound.agent_chat_port import (
    AgentChatPort,
)
from pr_auto_reviewer.application.ports.outbound.command_bus_port import (
    CommandBusPort,
)
from pr_auto_reviewer.application.ports.outbound.conversation_logger_port import (
    TranscriptMetadata,
)
from pr_auto_reviewer.application.ports.outbound.conversation_prompt_renderer_port import (
    ConversationPromptRendererPort,
)
from pr_auto_reviewer.application.ports.outbound.phase_assessment_port import (
    PhaseAssessmentPort,
)
from pr_auto_reviewer.application.services.phase_result_payload_codec import (
    PhaseResultPayloadCodec,
)
from pr_auto_reviewer.domain.entities.advisor_agent import AdvisorAgent
from pr_auto_reviewer.domain.entities.architect_agent import ArchitectAgent
from pr_auto_reviewer.domain.entities.engineer_agent import EngineerAgent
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
from pr_auto_reviewer.domain.value_objects.advisor_directive import (
    AdvisorDirective,
)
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
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.review_interaction_context import (
    ReviewInteractionContext,
)
from pr_auto_reviewer.domain.value_objects.review_phase import ReviewPhase
from pr_auto_reviewer.domain.value_objects.sub_agent_grade import (
    SubAgentGrade,
)
from pr_auto_reviewer.domain.value_objects.sub_agent_role import SubAgentRole


class PhaseAdvisorService(AssessPhasePort, PhaseAssessmentPort):
    """Grade a finished phase and each live turn the way the advisor role documents.

    The advisor does not review code itself: it watches what the peer
    sub-agent produces during *phase*, grades it against the task the
    manager assigned (S: impressive, A: amazing, B: okok, C: acceptable,
    D: whatever, F: don't do this!), and on an F reports the blocker to
    the manager, who re-plans the task before the phase restarts. A
    missing or unparseable advisor reply resolves to ``OKOK`` so a
    non-fatal grading failure never halts the review.
    """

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

    def execute(self, request: AssessPhaseRequest) -> AssessPhaseResponse:
        """Assess a phase from primitive request data."""
        phase_result = PhaseResultPayloadCodec.from_payload(request.phase_result)
        directive = self.assess(
            self._phase(request),
            request.assignment,
            phase_result or PhaseResult(),
            ReviewInteractionContext(
                review_session=request.review_session,
                pr_identifier_service=request.pr_identifier_service,
            ),
        )
        return AssessPhaseResponse(
            grade=directive.grade.value,
            feedback=directive.feedback,
            improved_prompt=directive.improved_prompt,
        )

    def assess(
        self,
        phase: ReviewPhase,
        assignment: str,
        phase_result: PhaseResult,
        interaction: ReviewInteractionContext,
    ) -> AdvisorDirective:
        """Assess a completed phase using domain values."""
        return self._assess(phase, assignment, phase_result, interaction)


    @staticmethod
    def _phase(request: AssessPhaseRequest) -> ReviewPhase:
        """Restore the phase domain value from primitive fields."""
        role = {
            "architect": ArchitectAgent,
            "engineer": EngineerAgent,
        }.get(request.role.strip().lower())
        return ReviewPhase(
            phase_id=request.phase_id,
            phase_name=request.phase_name,
            system_prompt=request.system_prompt,
            role=role() if role else None,
        )

    def _assess(
        self,
        phase: ReviewPhase,
        assignment: str,
        phase_result: PhaseResult,
        interaction: ReviewInteractionContext,
    ) -> AdvisorDirective:
        """Return the advisor's directive for the finished *phase*."""
        messages = self._build_messages(phase, assignment, phase_result)
        try:
            raw = self._chat_port.send(
                messages,
                purpose=ConversationPurpose.ADVISOR_PHASE,
                session_id=interaction.review_session,
            )
        except LlmUnavailableError:
            raise
        except Exception as exc:
            self._logger.warning(
                f"Advisor grading failed for phase {phase.phase_name}: {exc}"
            )
            raise
        directive = self._cap_unevidenced_grade(
            self._parse_directive(raw), phase_result,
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

    def observe(
        self,
        evidence: AdvisorTurnEvidence,
        review_session: str,
        pr_identifier_service: str = "",
    ) -> AdvisorDirective:
        """Grade one structured peer turn without receiving raw output."""
        messages = self._build_turn_messages(evidence)
        try:
            raw = self._chat_port.send(
                messages,
                purpose=ConversationPurpose.ADVISOR_TURN,
                session_id=review_session,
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
            review_session=review_session,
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
        """Emit a finished grading exchange for the transcript log."""
        if self._command_bus is None:
            return
        self._command_bus.dispatch(event)

    def _assigned_task(self, phase: ReviewPhase, assignment: str) -> str:
        """Render the task the manager assigned plus the peer's role contract."""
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

    def _build_messages(
        self,
        phase: ReviewPhase,
        assignment: str,
        phase_result: PhaseResult,
    ) -> list[ConversationMessage]:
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
                    "tool_evidence": PhaseAdvisorService._format_tool_evidence(
                        phase_result
                    ),
                },
            ),
        ]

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
        return (
            f"turns: {phase_result.turn_count}, "
            f"read_file: {phase_result.read_file_calls}, "
            f"run_snippet: {phase_result.run_snippet_calls}"
        )

    def _cap_unevidenced_grade(
        self, directive: AdvisorDirective, phase_result: PhaseResult,
    ) -> AdvisorDirective:
        """Demote S/A grades that lack ``run_snippet`` evidence.

        The advisor cannot see tool execution; an LLM can rationalize
        past the anti-praise prose clause and award IMPRESSIVE for a
        fabricated finding.  This mechanical cap enforces that a top
        grade with zero ``run_snippet`` calls is recorded as OKOK —
        both in the returned directive and in the published transcript.
        """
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
