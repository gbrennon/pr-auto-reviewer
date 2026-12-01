"""ReviewPullRequestPort — inbound port for reviewing a pull request."""

from typing import Protocol

from pr_auto_reviewer.application.dtos.requests.review_pull_request_request import (
    ReviewPullRequestRequest,
)
from pr_auto_reviewer.application.dtos.responses.review_pull_request_response import (
    ReviewPullRequestResponse,
)


class ReviewPullRequestPort(Protocol):
    def execute(self, request: ReviewPullRequestRequest) -> ReviewPullRequestResponse:
        ...
