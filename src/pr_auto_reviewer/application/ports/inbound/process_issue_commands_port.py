"""ProcessIssueCommandsPort — inbound application boundary for comment scans."""

from typing import Protocol

from pr_auto_reviewer.application.dtos.requests.process_issue_commands_request import (
    ProcessIssueCommandsRequest,
)
from pr_auto_reviewer.application.dtos.responses.process_issue_commands_response import (
    ProcessIssueCommandsResponse,
)


class ProcessIssueCommandsPort(Protocol):
    """Scan PR comments for commands and report how many were scanned."""

    def execute(
        self, request: ProcessIssueCommandsRequest,
    ) -> ProcessIssueCommandsResponse:
        ...
