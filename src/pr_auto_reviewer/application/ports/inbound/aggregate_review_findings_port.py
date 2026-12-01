"""AggregateReviewFindingsPort — inbound port for merging review findings."""

from typing import Protocol

from pr_auto_reviewer.application.dtos.requests.aggregate_review_findings_request import (
    AggregateReviewFindingsRequest,
)
from pr_auto_reviewer.application.dtos.responses.aggregate_review_findings_response import (
    AggregateReviewFindingsResponse,
)


class AggregateReviewFindingsPort(Protocol):
    """Deduplicate and merge review items into primitive review data."""

    def execute(
        self, request: AggregateReviewFindingsRequest
    ) -> AggregateReviewFindingsResponse:
        ...
