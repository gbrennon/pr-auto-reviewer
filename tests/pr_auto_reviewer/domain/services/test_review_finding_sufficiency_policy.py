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

    def test_approved_review_requires_nonblocking_finding_and_suggestion(self) -> None:
        review = CodeReview(
            verdict=ReviewVerdict.APPROVED,
            reason="Clean.",
            summary="Reviewed.",
            items=[],
            model_used="test-model",
        )

        sufficiency = ReviewFindingSufficiencyPolicy.assess(
            review,
            rejections=(),
            coverage_gaps=(),
        )

        assert sufficiency.coverage_gap_count == 2
        assert sufficiency.requires_feedback is True

    def test_approved_review_with_required_evidence_is_complete(self) -> None:
        item = ReviewFinding(
            file_path="src/main.py",
            severity=ItemSeverity.MINOR,
            category=IssueCategory.STYLE,
            description="Non-blocking concern.",
        )
        review = CodeReview(
            verdict=ReviewVerdict.APPROVED,
            reason="Clean.",
            summary="Reviewed.",
            items=[item],
            suggestions=[item],
            model_used="test-model",
        )

        sufficiency = ReviewFindingSufficiencyPolicy.assess(review, (), ())

        assert sufficiency.coverage_gap_count == 0
        assert sufficiency.requires_feedback is False

    def test_changes_requested_review_requires_blocking_finding(self) -> None:
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="Needs work.",
            summary="Review found concerns.",
            items=[
                ReviewFinding(
                    file_path="src/main.py",
                    severity=ItemSeverity.MINOR,
                    category=IssueCategory.STYLE,
                    description="Non-blocking concern.",
                )
            ],
            model_used="test-model",
        )

        sufficiency = ReviewFindingSufficiencyPolicy.assess(
            review,
            rejections=(),
            coverage_gaps=(),
        )

        assert sufficiency.coverage_gap_count == 1
        assert sufficiency.requires_feedback is True
