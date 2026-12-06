"""Outbound port for preparing domain issue content."""

from typing import Protocol

from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.value_objects.issue_content import IssueContent
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId


class IssueContentPreparationPort(Protocol):
    """Prepare tracker issue content from domain review evidence."""

    def prepare(self, pr_id: PullRequestId, finding: ReviewFinding) -> IssueContent:
        """Return title and body for one review finding."""
        ...
