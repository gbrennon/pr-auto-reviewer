from pr_auto_reviewer.application.services.review_state_coordinator import (
    ReviewStateCoordinator,
)
from pr_auto_reviewer.domain.entities.pull_request import PullRequest
from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.messages.commands.review_pull_request_command import (
    ReviewPullRequestCommand,
)
from pr_auto_reviewer.domain.services.blocking_review_policy import BlockingReviewPolicy
from pr_auto_reviewer.domain.services.review_history_policy import ReviewHistoryPolicy
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.commit_sha import CommitSha
from pr_auto_reviewer.domain.value_objects.issue_category import IssueCategory
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId
from pr_auto_reviewer.domain.value_objects.review_audit_result import ReviewAuditResult
from pr_auto_reviewer.domain.value_objects.review_finding_status import (
    ReviewFindingStatus,
)
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict


class TestReviewStateCoordinator:
    """Coordinate audited history without duplicating already merged records."""

    def test_does_not_recreate_resolved_audit_record_in_multi_phase_review(self) -> None:
        finding = ReviewFinding(
            id="9e0b01",
            severity=ItemSeverity.CRITICAL,
            category=IssueCategory.BUG,
            file_path="src/example.py",
            description="Handle the failure path",
            status=ReviewFindingStatus.RESOLVED,
            status_explanation="src/example.py:32 verified; tests pass",
        )
        review = CodeReview(
            verdict=ReviewVerdict.APPROVED,
            reason="No current findings",
            summary="The review is clean.",
            model_used="test-model",
            items=[finding],
        )
        pr = PullRequest(
            id=PullRequestId("forgejo:owner/repo", 279),
            title="Dashboard clarity",
            head_sha=CommitSha("head-sha"),
        )
        command = ReviewPullRequestCommand(
            pr_id=pr.id,
            head_sha=pr.head_sha,
            title=pr.title,
        )
        audit = ReviewAuditResult(items=(finding,))

        _, merged = ReviewStateCoordinator(
            ReviewHistoryPolicy(),
            BlockingReviewPolicy(),
            review_contains_audit=True,
        ).apply(pr, review, audit, command)

        assert [item.id for item in merged.items] == ["9e0b01"]
        assert merged.items[0].status is ReviewFindingStatus.RESOLVED
        assert merged.verdict is ReviewVerdict.APPROVED
