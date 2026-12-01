"""Adapt register issue commands to the primitive inbound contract."""

from pr_auto_reviewer.application.dtos.requests.register_issue_request import (
    RegisterIssueRequest,
)
from pr_auto_reviewer.application.ports.inbound.register_issue_port import (
    RegisterIssuePort,
)
from pr_auto_reviewer.domain.entities.issue import Issue
from pr_auto_reviewer.domain.messages.commands.register_issue_command import (
    RegisterIssueCommand,
)
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId


class RegisterIssueCommandAdapter:
    """Translate command-bus messages across the register issue DTO boundary."""

    def __init__(self, service: RegisterIssuePort) -> None:
        self._service = service

    def execute(self, command: RegisterIssueCommand) -> Issue:
        """Dispatch a primitive request and rebuild the domain issue result."""
        response = self._service.execute(
            RegisterIssueRequest(
                repository=command.pr_id.repository,
                pull_request_number=command.pr_id.number,
                issue_id=command.issue_id,
            )
        )
        return Issue(
            id=response.issue_id,
            repository=response.repository,
            title=response.title,
            body=response.body,
            source_pr_id=PullRequestId(
                repository=response.source_repository,
                number=response.source_pull_request_number,
            ),
            source_item_id=response.source_item_id,
            _is_closed=response.is_closed,
        )
