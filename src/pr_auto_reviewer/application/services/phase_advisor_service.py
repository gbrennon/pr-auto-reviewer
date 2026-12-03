"""Inbound facade for completed-phase advisor assessments."""

from __future__ import annotations

from pr_auto_reviewer.application.dtos.requests.assess_phase_request import (
    AssessPhaseRequest,
)
from pr_auto_reviewer.application.dtos.responses.assess_phase_response import (
    AssessPhaseResponse,
)
from pr_auto_reviewer.application.ports.inbound.assess_phase_port import (
    AssessPhasePort,
)
from pr_auto_reviewer.application.ports.outbound.phase_assessment_port import (
    PhaseAssessmentPort,
)
from pr_auto_reviewer.application.dtos.phase_result_payload_codec import (
    PhaseResultPayloadCodec,
)
from pr_auto_reviewer.domain.entities.architect_agent import ArchitectAgent
from pr_auto_reviewer.domain.entities.engineer_agent import EngineerAgent
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.review_interaction_context import (
    ReviewInteractionContext,
)
from pr_auto_reviewer.domain.value_objects.review_phase import ReviewPhase


class PhaseAdvisorService(AssessPhasePort):
    """Translate primitive assessment requests to the assessment collaborator."""

    def __init__(self, assessment_port: PhaseAssessmentPort) -> None:
        self._assessment_port = assessment_port

    def execute(self, request: AssessPhaseRequest) -> AssessPhaseResponse:
        """Assess a phase from primitive request data."""
        phase_result = PhaseResultPayloadCodec.from_payload(request.phase_result)
        directive = self._assessment_port.assess(
            phase=self._phase(request),
            assignment=request.assignment,
            phase_result=phase_result or PhaseResult(),
            interaction=ReviewInteractionContext(
                review_session=request.review_session,
                pr_identifier_service=request.pr_identifier_service,
            ),
        )
        return AssessPhaseResponse(
            grade=directive.grade.value,
            feedback=directive.feedback,
            improved_prompt=directive.improved_prompt,
        )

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
