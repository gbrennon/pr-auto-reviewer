"""Outbound mapping contract for multi-phase review DTOs."""

from typing import Protocol

from pr_auto_reviewer.application.dtos.requests.run_multi_phase_review_request import (
    RunMultiPhaseReviewRequest,
)
from pr_auto_reviewer.application.dtos.responses.run_multi_phase_review_response import (
    RunMultiPhaseReviewResponse,
)
from pr_auto_reviewer.domain.messages.commands.run_multi_phase_review_command import (
    RunMultiPhaseReviewCommand,
)
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview


class RunMultiPhaseReviewDtoMapperPort(Protocol):
    """Map primitive review requests and results at the application boundary."""

    def to_command(
        self, request: RunMultiPhaseReviewRequest
    ) -> RunMultiPhaseReviewCommand:
        """Create the domain command for a review request."""
        ...

    def to_request(
        self, command: RunMultiPhaseReviewCommand
    ) -> RunMultiPhaseReviewRequest:
        """Create a primitive request from a domain command."""
        ...

    def to_response(self, review: CodeReview) -> RunMultiPhaseReviewResponse:
        """Create a primitive response from the domain review."""
        ...

    def to_review(self, response: RunMultiPhaseReviewResponse) -> CodeReview:
        """Create the domain review from a primitive response."""
        ...
