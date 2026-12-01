"""Primitive input data for reviewing a pull request."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ReviewPullRequestRequest:
    """Identify a pull request and its review-trigger metadata."""

    repository: str
    pull_request_number: int
    head_sha: str
    title: str
    description: str = ""
    review_requested: bool = False
    force: bool = False
    target_branch: str = ""
    review_request_event_id: int | None = None
    latest_review_id: int | None = None
    latest_review_dismissed: bool = False
