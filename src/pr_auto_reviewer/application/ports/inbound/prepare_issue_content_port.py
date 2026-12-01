"""PrepareIssueContentPort — inbound port for preparing issue title and body."""

from typing import Protocol

from pr_auto_reviewer.application.dtos.requests.prepare_issue_content_request import (
    PrepareIssueContentRequest,
)
from pr_auto_reviewer.application.dtos.responses.prepare_issue_content_response import (
    PrepareIssueContentResponse,
)


class PrepareIssueContentPort(Protocol):
    """Inbound port for preparing tracker issue title and body from a review item.

    Delegates to a sub-agent to formulate an issue title and markdown body
    structured with Problem, Rationale, and Acceptance Criteria, or falls
    back to deterministic issue body generation if the model fails.
    """

    def execute(
        self, request: PrepareIssueContentRequest
    ) -> PrepareIssueContentResponse:
        """Prepare primitive tracker issue content for the request."""
        ...
