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
from pr_auto_reviewer.application.ports.outbound.multi_phase_review_command_runner_port import (
    MultiPhaseReviewCommandRunnerPort,
)
from pr_auto_reviewer.application.ports.outbound.run_multi_phase_review_dto_mapper_port import (
    RunMultiPhaseReviewDtoMapperPort,
)
from pr_auto_reviewer.application.services.multi_phase_review_dependencies import (
    MultiPhaseReviewDependencies,
)
from pr_auto_reviewer.application.services.multi_phase_review_runner import (
    MultiPhaseReviewRunner,
)


class MultiPhaseReviewOrchestratorService(RunMultiPhaseReviewPort):
    """Translate primitive requests into the multi-phase review runner."""

    def __init__(
        self,
        dependencies: MultiPhaseReviewDependencies,
        runner: MultiPhaseReviewCommandRunnerPort | None = None,
        *,
        dto_mapper: RunMultiPhaseReviewDtoMapperPort,
    ) -> None:
        self._dto_mapper = dto_mapper
        self._runner = runner or MultiPhaseReviewRunner(dependencies)

    def execute(
        self,
        request: RunMultiPhaseReviewRequest,
    ) -> RunMultiPhaseReviewResponse:
        """Execute a primitive request through the inbound port."""
        command = self._dto_mapper.to_command(request)
        return self._dto_mapper.to_response(self._runner.run(command))
