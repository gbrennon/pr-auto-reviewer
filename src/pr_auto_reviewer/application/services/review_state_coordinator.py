"""Coordinate historical review state and blocker lifecycle state."""

from __future__ import annotations

from collections.abc import Iterable

from pr_auto_reviewer.domain.entities.pull_request import PullRequest
from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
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

    def _record_ids(self, records: Iterable[ReviewFinding]) -> set[str]:
        """Return stable identifiers for review records."""
        return {record.id for record in records if record.id}

    def _ids_are_contained(
        self,
        expected: Iterable[ReviewFinding],
        actual: Iterable[ReviewFinding],
    ) -> bool:
        """Return whether every expected record appears in the actual records."""
        expected_ids = self._record_ids(expected)
        return not expected_ids or expected_ids <= self._record_ids(actual)

    def _audit_records_are_present(
        self, review: CodeReview, audit: ReviewAuditResult,
    ) -> bool:
        """Return whether every audited record is already in the review."""
        if not audit.items and not audit.suggestions:
            return False
        return (
            self._ids_are_contained(audit.items, review.items)
            and self._ids_are_contained(audit.suggestions, review.suggestions)
        )

    def _review_contains_audited_records(
        self, review: CodeReview, audit: ReviewAuditResult | None,
    ) -> bool:
        """Return whether multi-phase output already materialized audit records."""
        if not self._review_contains_audit:
            return False
        if audit is None:
            return False
        return self._audit_records_are_present(review, audit)

    def apply(
        self,
        pr: PullRequest,
        review: CodeReview,
        audit: ReviewAuditResult | None,
        command: ReviewPullRequestCommand,
    ) -> tuple[PullRequest, CodeReview]:
        """Apply audited history, blocker lifecycle, and verdict corrections."""
        del command
        if not self._review_contains_audited_records(review, audit):
            review = self._history_policy.merge(
                review,
                audit,
                self._history_policy.historical_ids(pr),
                review_contains_audit=self._review_contains_audit,
            )
        if audit is not None:
            pr = pr.apply_audit_result(audit)
        return self._blocking_policy.apply(pr, review)
