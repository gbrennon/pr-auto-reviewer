"""IssueContentPreparerService — exposes the inbound issue-content use case."""

from __future__ import annotations

from pr_auto_reviewer.application.dtos.requests.prepare_issue_content_request import (
    PrepareIssueContentRequest,
)
from pr_auto_reviewer.application.dtos.responses.prepare_issue_content_response import (
    PrepareIssueContentResponse,
)
from pr_auto_reviewer.application.ports.inbound.prepare_issue_content_port import (
    PrepareIssueContentPort,
)
from pr_auto_reviewer.application.ports.outbound.issue_content_preparation_port import (
    IssueContentPreparationPort,
)
from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.value_objects.issue_content import IssueContent
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId


class IssueContentPreparerService(PrepareIssueContentPort):
    """Expose primitive issue-content preparation through the inbound port."""

    def __init__(
        self, issue_content_preparation: IssueContentPreparationPort
    ) -> None:
        self._issue_content_preparation = issue_content_preparation

    def execute(
        self, request: PrepareIssueContentRequest
    ) -> PrepareIssueContentResponse:
        """Prepare tracker issue content for primitive request data."""
        pr_id = PullRequestId(
            repository=request.repository,
            number=request.pull_request_number,
        )
        finding = self._build_finding(request)
        content = self._issue_content_preparation.prepare(pr_id, finding)
        return self._to_response(content)

    def _build_finding(self, request: PrepareIssueContentRequest) -> ReviewFinding:
        return ReviewFinding(
            id=request.item_id,
            severity=request.severity,
            category=request.category,
            file_path=request.file_path,
            description=request.description,
            line=request.line,
            current_code=request.current_code,
            suggested_fix=request.suggested_fix,
            root_cause=request.root_cause,
            reproduction=request.reproduction,
            acceptance_criteria=request.acceptance_criteria,
            detection_method=request.detection_method,
            status=request.status,
            status_explanation=request.status_explanation,
        )

    def _to_response(self, content: IssueContent) -> PrepareIssueContentResponse:
        return PrepareIssueContentResponse(
            title=content.title,
            body=content.body,
        )
