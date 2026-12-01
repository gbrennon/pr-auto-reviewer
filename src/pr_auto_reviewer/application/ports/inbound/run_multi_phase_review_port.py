"""RunMultiPhaseReviewPort — inbound port for executing a multi-phase review plan."""

from typing import Protocol

from pr_auto_reviewer.application.dtos.requests.run_multi_phase_review_request import (
    RunMultiPhaseReviewRequest,
)
from pr_auto_reviewer.application.dtos.responses.run_multi_phase_review_response import (
    RunMultiPhaseReviewResponse,
)


class RunMultiPhaseReviewPort(Protocol):
    """Execute a full multi-phase review plan with retry and feedback loops."""

    def execute(
        self,
        request: RunMultiPhaseReviewRequest,
    ) -> RunMultiPhaseReviewResponse:
        ...
