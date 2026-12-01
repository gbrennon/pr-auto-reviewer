"""RegisterIssuePort — inbound port for registering a review item as a tracker issue."""

from typing import Protocol

from pr_auto_reviewer.application.dtos.requests.register_issue_request import (
    RegisterIssueRequest,
)
from pr_auto_reviewer.application.dtos.responses.register_issue_response import (
    RegisterIssueResponse,
)


class RegisterIssuePort(Protocol):
    """Inbound port for registering a single review item as a tracker issue.

    Satisfied by any object that implements ``execute`` with a
    ``RegisterIssueRequest``. The request carries the PR identity and the
    short issue ID extracted from the triggering comment.
    """

    def execute(self, request: RegisterIssueRequest) -> RegisterIssueResponse:
        """Register the requested review item and return primitive issue data."""
        ...
