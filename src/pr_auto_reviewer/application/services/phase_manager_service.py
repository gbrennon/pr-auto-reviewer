"""Inbound facade for next-phase manager briefings."""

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
from pr_auto_reviewer.application.ports.outbound.next_phase_briefing_port import (
    NextPhaseBriefingPort,
)
from pr_auto_reviewer.domain.entities.architect_agent import ArchitectAgent
from pr_auto_reviewer.domain.entities.engineer_agent import EngineerAgent
from pr_auto_reviewer.domain.value_objects.review_interaction_context import (
    ReviewInteractionContext,
)
from pr_auto_reviewer.domain.value_objects.review_phase import ReviewPhase


class PhaseManagerService(BriefNextPhasePort):
    """Translate primitive briefing requests to the briefing collaborator."""

    def __init__(self, briefing_port: NextPhaseBriefingPort) -> None:
        self._briefing_port = briefing_port

    def execute(self, request: BriefNextPhaseRequest) -> BriefNextPhaseResponse:
        """Brief a phase from primitive request data."""
        assignment = self._briefing_port.brief(
            phase=self._phase(request),
            findings_summary=request.findings_summary,
            interaction=ReviewInteractionContext(
                review_session=request.review_session,
                pr_identifier_service=request.pr_identifier_service,
            ),
        )
        return BriefNextPhaseResponse(assignment=assignment)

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