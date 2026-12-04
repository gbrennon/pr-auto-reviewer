from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.services.review_finding_sufficiency_policy import (
    ReviewFindingSufficiencyPolicy,
)
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.issue_category import IssueCategory
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict


class TestReviewFindingSufficiencyPolicy:
    """Test the pure sufficiency assessment policy."""

    def test_assess_counts_accepted_candidates_without_rejection_evidence(
        self,
    ) -> None:
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="Issue found.",
            summary="Actionable review.",
            items=[
                ReviewFinding(
                    file_path="src/main.py",
                    line="10",
                    severity=ItemSeverity.MAJOR,
                    category=IssueCategory.BUG,
                    description="Issue.",
                ),
            ],
            model_used="test-model",
        )

        sufficiency = ReviewFindingSufficiencyPolicy.assess(
            review,
            rejections=(),
            coverage_gaps=(),
        )

        assert sufficiency.accepted_count == 1
        assert sufficiency.invalid_count == 0
        assert sufficiency.refuted_count == 0
        assert sufficiency.requires_feedback is False
