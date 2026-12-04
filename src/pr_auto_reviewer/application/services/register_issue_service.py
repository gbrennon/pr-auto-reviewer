"""RegisterIssueService — registers a single review item as a tracker issue."""

from __future__ import annotations

from collections.abc import Sequence

from pr_auto_reviewer.application.dtos.requests.register_issue_request import (
    RegisterIssueRequest,
)
from pr_auto_reviewer.application.dtos.responses.register_issue_response import (
    RegisterIssueResponse,
)
from pr_auto_reviewer.application.ports.inbound.register_issue_port import (
    RegisterIssuePort,
)
from pr_auto_reviewer.application.ports.outbound.issue_content_preparation_port import (
    IssueContentPreparationPort,
)
from pr_auto_reviewer.application.ports.outbound.issue_tracker_port import (
    IssueTrackerPort,
)
from pr_auto_reviewer.application.ports.outbound.pull_request_repository_port import (
    PullRequestRepositoryPort,
)
from pr_auto_reviewer.domain.entities.issue import Issue
from pr_auto_reviewer.domain.entities.pull_request import PullRequest
from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.exceptions.pull_request_not_found_error import (
    PullRequestNotFoundError,
)
from pr_auto_reviewer.domain.exceptions.review_finding_not_found_error import (
    ReviewFindingNotFoundError,
)
from pr_auto_reviewer.domain.ports.logger_port import LoggerPort
from pr_auto_reviewer.domain.value_objects.issue_content import IssueContent
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId


class RegisterIssueService(RegisterIssuePort):
    """Registers a single review item as a tracker issue on the remote platform."""

    def __init__(
        self,
        pr_repository: PullRequestRepositoryPort,
        issue_content_preparer: IssueContentPreparationPort,
        issue_tracker: IssueTrackerPort,
        logger: LoggerPort,
    ) -> None:
        self._pr_repository = pr_repository
        self._issue_content_preparer = issue_content_preparer
        self._issue_tracker = issue_tracker
        self._logger = logger

    def execute(
        self, request: RegisterIssueRequest
    ) -> RegisterIssueResponse:
        """Register the requested review item and return primitive issue data."""
        pr_id = PullRequestId(
            repository=request.repository,
            number=request.pull_request_number,
        )
        self._logger.info(
            f"Registering issue '{request.issue_id}' for PR {pr_id}"
        )

        pr = self._pr_repository.find(pr_id)
        if pr is None:
            raise PullRequestNotFoundError(f"PullRequest {pr_id} not found")

        item = self._find_item(pr.latest_review_findings(), request.issue_id)
        content = self._prepare_content(pr, item)

        created_issue = self._issue_tracker.create(
            repository=pr.id.repository,
            title=content.title,
            body=content.body,
            source_pr_id=pr.id,
            source_item_id=item.id,
        )

        self._logger.info(
            f"Issue '{request.issue_id}' registered for PR {pr_id} "
            f"as issue #{created_issue.id}"
        )
        return self._to_response(created_issue)

    def _prepare_content(
        self, pr: PullRequest, item: ReviewFinding,
    ) -> IssueContent:
        return self._issue_content_preparer.prepare(pr.id, item)


    def _to_response(self, issue: Issue) -> RegisterIssueResponse:
        return RegisterIssueResponse(
            issue_id=issue.id,
            repository=issue.repository,
            title=issue.title,
            body=issue.body,
            source_repository=issue.source_pr_id.repository,
            source_pull_request_number=issue.source_pr_id.number,
            source_item_id=issue.source_item_id,
            is_closed=issue.is_closed(),
        )

    def _find_item(self, items: Sequence[ReviewFinding], issue_id: str) -> ReviewFinding:
        for item in items:
            if item.id == issue_id:
                return item

        raise ReviewFindingNotFoundError(
            f"review item '{issue_id}' not found in the latest review"
        )
