"""Inbound facade for multi-phase review orchestration."""

from __future__ import annotations

from pr_auto_reviewer.application.dtos.requests.run_multi_phase_review_request import (
    RunMultiPhaseReviewRequest,
)
from pr_auto_reviewer.application.dtos.responses.run_multi_phase_review_response import (
    RunMultiPhaseReviewResponse,
)
from pr_auto_reviewer.application.ports.inbound.run_multi_phase_review_port import (
    RunMultiPhaseReviewPort,
)
from pr_auto_reviewer.application.services.multi_phase_review_dependencies import (
    MultiPhaseReviewDependencies,
)
from pr_auto_reviewer.application.services.phase_sequence_runner import (
    PhaseSequenceRunner,
)
from pr_auto_reviewer.application.services.review_attempt_runner import (
    ReviewAttemptRunner,
)
from pr_auto_reviewer.application.services.run_multi_phase_review_dto_mapper import (
    RunMultiPhaseReviewDtoMapper,
)
from pr_auto_reviewer.domain.messages.commands.run_multi_phase_review_command import (
    RunMultiPhaseReviewCommand,
)
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview


class MultiPhaseReviewOrchestratorService(RunMultiPhaseReviewPort):
    """Reset per-review state and delegate through the focused runners."""

    def __init__(self, dependencies: MultiPhaseReviewDependencies) -> None:
        self._dependencies = dependencies
        self._dto_mapper = RunMultiPhaseReviewDtoMapper()
        self._attempt_runner = ReviewAttemptRunner(dependencies)
        self._phase_sequence_runner = PhaseSequenceRunner(dependencies)

    def execute(
        self,
        request: RunMultiPhaseReviewRequest,
    ) -> RunMultiPhaseReviewResponse:
        """Execute a primitive request through the inbound port."""
        command = self._dto_mapper.to_command(request)
        return self._dto_mapper.to_response(self.run(command))

    def run(self, command: RunMultiPhaseReviewCommand) -> CodeReview:
        """Run a domain command through the internal orchestration seam."""
        if self._dependencies.chat_client is not None:
            self._dependencies.chat_client.reset_budget()
        return self._attempt_runner.run(
            command,
            phase_callback=self._phase_sequence_runner.run,
        )


