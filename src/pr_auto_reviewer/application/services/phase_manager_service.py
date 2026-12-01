"""PhaseManagerService — assigns a focused task for the upcoming phase."""

from __future__ import annotations

from pr_auto_reviewer.application.dtos.requests.brief_next_phase_request import (
    BriefNextPhaseRequest,
)
from pr_auto_reviewer.application.dtos.responses.brief_next_phase_response import (
    BriefNextPhaseResponse,
)
from pr_auto_reviewer.application.ports.inbound.brief_next_phase_port import (
    BriefNextPhasePort,
)
from pr_auto_reviewer.application.ports.outbound.agent_chat_port import (
    AgentChatPort,
)
from pr_auto_reviewer.application.ports.outbound.command_bus_port import (
    CommandBusPort,
)
from pr_auto_reviewer.application.ports.outbound.conversation_prompt_renderer_port import (
    ConversationPromptRendererPort,
)
from pr_auto_reviewer.application.ports.outbound.next_phase_briefing_port import (
    NextPhaseBriefingPort,
)
from pr_auto_reviewer.application.services.identifier_grounding_filter_service import (
    IdentifierGroundingFilterService,
)
from pr_auto_reviewer.domain.entities.architect_agent import ArchitectAgent
from pr_auto_reviewer.domain.entities.engineer_agent import EngineerAgent
from pr_auto_reviewer.domain.entities.manager_agent import ManagerAgent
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
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.conversation_prompt import (
    ConversationPrompt,
)
from pr_auto_reviewer.domain.value_objects.conversation_purpose import (
    ConversationPurpose,
)
from pr_auto_reviewer.domain.value_objects.review_interaction_context import (
    ReviewInteractionContext,
)
from pr_auto_reviewer.domain.value_objects.review_phase import ReviewPhase
from pr_auto_reviewer.domain.value_objects.sub_agent_role import SubAgentRole


class PhaseManagerService(BriefNextPhasePort, NextPhaseBriefingPort):
    """Refine the next phase's task between phases, as the manager role documents.

    The manager acts at the start of the review and between phases: it
    reads what the completed phases produced and hands the next phase a
    focused task so a phase never re-reviews findings another phase
    owns. A non-fatal or empty manager reply yields an empty brief so
    the review proceeds unchanged.
    """

    def __init__(
        self,
        chat_port: AgentChatPort,
        prompt_renderer: ConversationPromptRendererPort,
        logger: LoggerPort,
        command_bus: CommandBusPort | None = None,
    ) -> None:
        self._chat_port = chat_port
        self._command_bus = command_bus
        self._prompt_renderer = prompt_renderer
        self._logger = logger
        self._identifier_filter = IdentifierGroundingFilterService(logger)
    def execute(self, request: BriefNextPhaseRequest) -> BriefNextPhaseResponse:
        """Brief a phase from primitive request data."""
        assignment = self.brief(
            self._phase(request),
            request.findings_summary,
            ReviewInteractionContext(
                review_session=request.review_session,
                pr_identifier_service=request.pr_identifier_service,
            ),
        )
        return BriefNextPhaseResponse(assignment=assignment)

    def brief(
        self,
        phase: ReviewPhase,
        findings_summary: str,
        interaction: ReviewInteractionContext,
    ) -> str:
        """Brief a phase using domain values."""
        return self._brief(phase, findings_summary, interaction)

    @staticmethod
    def _phase(request: BriefNextPhaseRequest) -> ReviewPhase:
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
    def _brief(
        self,
        next_phase: ReviewPhase,
        findings_summary: str,
        interaction: ReviewInteractionContext,
    ) -> str:
        """Return the validated assignment text for *next_phase*."""
        messages = self._build_messages(next_phase, findings_summary)
        raw = self._send_brief(
            messages, next_phase.phase_name, interaction.review_session,
        )
        if not isinstance(raw, str) or not raw.strip():
            raise LlmResponseMalformedError(str(raw))
        brief = raw.strip()
        evidence = self._grounding_evidence(next_phase, findings_summary)
        grounded = self._identifier_filter.strip_unobserved(brief, evidence)
        if grounded != brief:
            self._logger.warning(
                f"Manager brief for phase {next_phase.phase_name} cited unevidenced "
                "identifiers; genericized before use"
            )
            brief = grounded
        self._publish_exchange(AgentExchangeEvent(
            role=SubAgentRole.MANAGER,
            phase_name=next_phase.phase_name,
            pr_identifier_service=interaction.pr_identifier_service,
            review_session=interaction.review_session,
            messages=[
                *messages,
                ConversationMessage(role="assistant", content=raw),
            ],
        ))
        self._logger.info(
            f"Manager briefed phase {next_phase.phase_name} between phases"
        )
        return brief


    def _send_brief(
        self,
        messages: list[ConversationMessage],
        phase_name: str,
        review_session: str,
    ) -> str:
        """Send a manager brief, preserving fatal LLM availability errors."""
        try:
            return self._chat_port.send(
                messages,
                purpose=ConversationPurpose.MANAGER_BRIEF,
                session_id=review_session,
            )
        except LlmUnavailableError:
            raise
        except Exception as exc:
            self._logger.warning(
                f"Manager briefing failed for phase {phase_name}: {exc}"
            )
            raise

    def _grounding_evidence(
        self, next_phase: ReviewPhase, findings_summary: str,
    ) -> str:
        """Return the observed text a brief may legitimately reference."""
        peer = next_phase.role
        role_text = ""
        if peer is not None:
            role_text = (
                f"{peer.role}\n{peer.responsibility}\n{peer.behavior}"
            )
        return (
            f"{findings_summary}\n{role_text}\n"
            f"{next_phase.system_prompt}"
        )

    def _publish_exchange(self, event: AgentExchangeEvent) -> None:
        """Emit a finished briefing exchange for the transcript log."""
        if self._command_bus is None:
            return
        self._command_bus.dispatch(event)

    def _build_messages(
        self, next_phase: ReviewPhase, findings_summary: str,
    ) -> list[ConversationMessage]:
        """Compose the manager's between-phases assignment prompt."""
        peer = next_phase.role
        role_text = ""
        if peer is not None:
            role_text = (
                f"Upcoming phase peer: {peer.role}.\n"
                f"Responsibility: {peer.responsibility}\n"
                f"Behavior: {peer.behavior}"
            )
        return [
            self._prompt_renderer.render(
                ConversationPrompt.MANAGER_BRIEF_SYSTEM,
                {"manager": ManagerAgent()},
            ),
            self._prompt_renderer.render(
                ConversationPrompt.MANAGER_BRIEF_USER,
                {
                    "role_text": role_text,
                    "phase_name": next_phase.phase_name,
                    "phase_instructions": next_phase.system_prompt,
                    "findings_summary": findings_summary or "(none)",
                },
            ),
        ]