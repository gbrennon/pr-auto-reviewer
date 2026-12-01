"""Adapt domain multi-phase commands to the primitive inbound review port."""

from pr_auto_reviewer.application.ports.inbound.run_multi_phase_review_port import (
    RunMultiPhaseReviewPort,
)
from pr_auto_reviewer.application.services.run_multi_phase_review_dto_mapper import (
    RunMultiPhaseReviewDtoMapper,
)
from pr_auto_reviewer.domain.messages.commands.run_multi_phase_review_command import (
    RunMultiPhaseReviewCommand,
)
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview


class RunMultiPhaseReviewCommandAdapter:
    """Translate command-bus domain values at the multi-phase port boundary."""

    def __init__(
        self,
        orchestrator: RunMultiPhaseReviewPort,
        mapper: RunMultiPhaseReviewDtoMapper | None = None,
    ) -> None:
        self._orchestrator = orchestrator
        self._mapper = mapper or RunMultiPhaseReviewDtoMapper()

    def execute(self, command: RunMultiPhaseReviewCommand) -> CodeReview:
        """Dispatch a flattened request and rebuild its domain response."""
        response = self._orchestrator.execute(self._mapper.to_request(command))
        return self._mapper.to_review(response)
