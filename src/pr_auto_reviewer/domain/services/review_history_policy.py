"""Pure policies for historical review evidence and lifecycle merging."""

from __future__ import annotations

from ..entities.pull_request import PullRequest
from ..value_objects.code_review import CodeReview
from ..value_objects.pull_request_diff import PullRequestDiff
from ..value_objects.review_audit_result import ReviewAuditResult
from .review_history_merger import ReviewHistoryMerger
from .review_history_projection import ReviewHistoryProjection
from .review_history_record_policy import ReviewHistoryRecordPolicy


class ReviewHistoryPolicy:
    """Project, reserve, and merge historical review records."""

    def __init__(self) -> None:
        self._merger = ReviewHistoryMerger()
        self._projection = ReviewHistoryProjection()
        self._record_policy = ReviewHistoryRecordPolicy()

    def historical_ids(self, pr: PullRequest) -> frozenset[str]:
        """Return every ID reserved by persisted evidence and lifecycles."""
        return self._record_policy.historical_ids(pr)

    def audit_covers_history(
        self, pr: PullRequest, audit: ReviewAuditResult
    ) -> bool:
        """Return whether an audit result includes every identified record."""
        return self._record_policy.audit_covers_history(pr, audit)

    def fail_closed(
        self, pr: PullRequest, diff: PullRequestDiff
    ) -> ReviewAuditResult:
        """Carry active history forward as open when auditing is unavailable."""
        return self._projection.fail_closed(pr, diff)

    def augment_description(
        self, description: str | None, pr: PullRequest
    ) -> str | None:
        """Append unresolved blocking records to the review description."""
        return self._record_policy.augment_description(description, pr)

    def merge(
        self,
        review: CodeReview,
        audit: ReviewAuditResult | None,
        reserved_ids: frozenset[str],
        review_contains_audit: bool = False,
    ) -> CodeReview:
        """Merge audited records while retaining terminal recurrence semantics."""
        return self._merger.merge(
            review,
            audit,
            reserved_ids,
            review_contains_audit,
        )
