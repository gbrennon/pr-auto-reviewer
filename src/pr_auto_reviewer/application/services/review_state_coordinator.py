"""Coordinate historical review state and blocker lifecycle state."""

from __future__ import annotations

from pr_auto_reviewer.domain.entities.pull_request import PullRequest
from pr_auto_reviewer.domain.messages.commands.review_pull_request_command import (
    ReviewPullRequestCommand,
)
from pr_auto_reviewer.domain.services.blocking_review_policy import BlockingReviewPolicy
from pr_auto_reviewer.domain.services.review_history_policy import ReviewHistoryPolicy
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.review_audit_result import ReviewAuditResult


class ReviewStateCoordinator:
    """Apply history and blocker state transitions before publication."""

    def __init__(
        self,
        history_policy: ReviewHistoryPolicy,
        blocking_policy: BlockingReviewPolicy,
        review_contains_audit: bool = False,
    ) -> None:
        self._history_policy = history_policy
        self._blocking_policy = blocking_policy
        self._review_contains_audit = review_contains_audit

    def apply(
        self,
        pr: PullRequest,
        review: CodeReview,
        audit: ReviewAuditResult | None,
        command: ReviewPullRequestCommand,
    ) -> tuple[PullRequest, CodeReview]:
        """Apply audited history, blocker lifecycle, and verdict corrections."""
        del command
        review = self._history_policy.merge(
            review,
            audit,
            self._history_policy.historical_ids(pr),
            review_contains_audit=self._review_contains_audit,
        )
        if audit is not None:
            pr = pr.apply_audit_result(audit)
        return self._blocking_policy.apply(pr, review)
