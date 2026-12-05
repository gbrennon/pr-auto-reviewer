from pr_auto_reviewer.application.services.review_result_enricher import (
    ReviewResultEnricher,
)
from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.commit_sha import CommitSha
from pr_auto_reviewer.domain.value_objects.issue_category import IssueCategory
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity
from pr_auto_reviewer.domain.value_objects.pull_request_diff import PullRequestDiff
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict


class TestReviewResultEnricher:
    """Ensure every persisted review finding has a stable unique identifier."""

    def test_assigns_unique_ids_to_items_suggestions_and_praise(self) -> None:
        records = [
            ReviewFinding(
                id="",
                severity=ItemSeverity.INFO,
                category=IssueCategory.GENERAL,
                file_path=None,
                description=f"Record {index}",
            )
            for index in range(3)
        ]
        review = CodeReview(
            verdict=ReviewVerdict.APPROVED,
            reason="Clean review",
            summary="No blocking issues.",
            model_used="test-model",
            items=[records[0]],
            suggestions=[records[1]],
            praise=[records[2]],
        )
        diff = PullRequestDiff(
            pr_id=PullRequestId("forgejo:owner/repo", 1),
            head_sha=CommitSha("head-sha"),
            diff_content="",
        )

        result = ReviewResultEnricher().enrich(review, diff)

        ids = [item.id for item in (*result.items, *result.suggestions, *result.praise)]
        assert all(ids)
        assert len(ids) == len(set(ids))
