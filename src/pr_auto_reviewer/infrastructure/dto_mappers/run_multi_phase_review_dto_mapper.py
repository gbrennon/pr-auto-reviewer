"""Map multi-phase review DTOs to and from domain values."""

from __future__ import annotations

from pathlib import Path

from pr_auto_reviewer.application.dtos.primitive_json import JsonObject, JsonValue
from pr_auto_reviewer.application.dtos.requests.run_multi_phase_review_request import (
    RunMultiPhaseReviewRequest,
)
from pr_auto_reviewer.application.dtos.responses.run_multi_phase_review_response import (
    RunMultiPhaseReviewResponse,
)
from pr_auto_reviewer.application.dtos.review_finding_mapper import ReviewFindingMapper
from pr_auto_reviewer.application.ports.outbound.run_multi_phase_review_dto_mapper_port import (
    RunMultiPhaseReviewDtoMapperPort,
)
from pr_auto_reviewer.domain.entities.advisor_agent import AdvisorAgent
from pr_auto_reviewer.domain.entities.architect_agent import ArchitectAgent
from pr_auto_reviewer.domain.entities.engineer_agent import EngineerAgent
from pr_auto_reviewer.domain.entities.explorer_agent import ExplorerAgent
from pr_auto_reviewer.domain.entities.manager_agent import ManagerAgent
from pr_auto_reviewer.domain.entities.reviewer_agent import ReviewerAgent
from pr_auto_reviewer.domain.entities.sub_agent import SubAgent
from pr_auto_reviewer.domain.messages.commands.run_multi_phase_review_command import (
    RunMultiPhaseReviewCommand,
)
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.review_phase import ReviewPhase
from pr_auto_reviewer.domain.value_objects.review_plan import ReviewPlan
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict


class RunMultiPhaseReviewDtoMapper(RunMultiPhaseReviewDtoMapperPort):
    """Translate multi-phase primitive DTOs and domain values."""

    def __init__(self, item_mapper: ReviewFindingMapper | None = None) -> None:
        self._item_mapper = item_mapper or ReviewFindingMapper()

    def to_request(
        self, command: RunMultiPhaseReviewCommand
    ) -> RunMultiPhaseReviewRequest:
        """Flatten a domain command for an inbound DTO port."""
        return RunMultiPhaseReviewRequest(
            phases=tuple(self._phase_json(phase) for phase in command.plan.phases),
            methodology=command.plan.methodology,
            repo_path=str(command.repo_path),
            changed_files=tuple(command.changed_files),
            model=command.model,
            review_session=command.review_session,
            suggestions_phase_id=command.plan.suggestions_phase_id,
            manager_brief=command.plan.manager_brief,
            base_sha=command.base_sha,
            existing_item_ids=tuple(command.existing_item_ids),
            prior_items=tuple(
                self._item_mapper.to_json(item) for item in command.prior_items
            ),
            prior_suggestions=tuple(
                self._item_mapper.to_json(item) for item in command.prior_suggestions
            ),
            execution_control=command.execution_control,
        )

    def to_command(
        self, request: RunMultiPhaseReviewRequest
    ) -> RunMultiPhaseReviewCommand:
        """Rebuild a domain command at the application boundary."""
        plan = ReviewPlan(
            phases=tuple(self._phase(data) for data in request.phases),
            methodology=request.methodology,
            suggestions_phase_id=request.suggestions_phase_id,
            manager_brief=request.manager_brief,
        )
        return RunMultiPhaseReviewCommand(
            plan=plan,
            repo_path=Path(request.repo_path),
            changed_files=list(request.changed_files),
            model=request.model,
            review_session=request.review_session,
            base_sha=request.base_sha,
            existing_item_ids=frozenset(request.existing_item_ids),
            prior_items=[
                self._item_mapper.from_json(item) for item in request.prior_items
            ],
            prior_suggestions=[
                self._item_mapper.from_json(item) for item in request.prior_suggestions
            ],
            execution_control=request.execution_control,
        )

    def to_response(self, review: CodeReview) -> RunMultiPhaseReviewResponse:
        """Flatten every CodeReview field into primitive response data."""
        return RunMultiPhaseReviewResponse(
            verdict=review.verdict.value,
            reason=review.reason,
            summary=review.summary,
            items=tuple(self._item_mapper.to_json(item) for item in review.items),
            suggestions=tuple(
                self._item_mapper.to_json(item) for item in review.suggestions
            ),
            praise=tuple(self._item_mapper.to_json(item) for item in review.praise),
            model_used=review.model_used,
        )

    def to_review(self, response: RunMultiPhaseReviewResponse) -> CodeReview:
        """Rebuild a CodeReview from primitive response data."""
        return CodeReview(
            verdict=ReviewVerdict(response.verdict),
            reason=response.reason,
            summary=response.summary,
            items=[self._item_mapper.from_json(item) for item in response.items],
            suggestions=[
                self._item_mapper.from_json(item) for item in response.suggestions
            ],
            praise=[self._item_mapper.from_json(item) for item in response.praise],
            model_used=response.model_used,
        )

    def _phase_json(self, phase: ReviewPhase) -> JsonObject:
        return {
            "phase_id": phase.phase_id,
            "phase_name": phase.phase_name,
            "system_prompt": phase.system_prompt,
            "role": phase.role.role if phase.role is not None else None,
        }

    def _phase(self, data: JsonObject) -> ReviewPhase:
        return ReviewPhase(
            phase_id=self._text(data.get("phase_id")),
            phase_name=self._text(data.get("phase_name")),
            system_prompt=self._text(data.get("system_prompt")),
            role=self._role(data.get("role")),
        )

    def _role(self, value: JsonValue) -> SubAgent | None:
        role_types: dict[str, type[SubAgent]] = {
            "advisor": AdvisorAgent,
            "architect": ArchitectAgent,
            "engineer": EngineerAgent,
            "explorer": ExplorerAgent,
            "manager": ManagerAgent,
            "reviewer": ReviewerAgent,
        }
        if not isinstance(value, str):
            return None
        role_type = role_types.get(value)
        if role_type is None:
            raise ValueError(f"Unknown review phase role: {value}")
        return role_type()

    def _text(self, value: JsonValue) -> str:
        return value if isinstance(value, str) else "" if value is None else str(value)
