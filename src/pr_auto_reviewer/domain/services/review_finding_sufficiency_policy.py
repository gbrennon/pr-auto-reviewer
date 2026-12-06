"""Policy for assessing review-item candidate sufficiency."""

from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.review_finding_rejection import (
    ReviewFindingRejection,
)
from pr_auto_reviewer.domain.value_objects.review_finding_sufficiency import (
    ReviewFindingSufficiency,
)


class ReviewFindingSufficiencyPolicy:
    """Assess whether reported candidates survived validation and verification."""

    @staticmethod
    def assess(
        review: CodeReview,
        rejections: tuple[ReviewFindingRejection, ...],
        coverage_gaps: tuple[str, ...],
    ) -> ReviewFindingSufficiency:
        """Return sufficiency evidence for a review attempt."""
        invalid_count = sum(
            not rejection.requires_reexamination for rejection in rejections
        )
        refuted_count = sum(
            rejection.requires_reexamination for rejection in rejections
        )
        required_evidence_gaps = ReviewFindingSufficiencyPolicy._required_evidence_gaps(
            review
        )
        return ReviewFindingSufficiency(
            accepted_count=len(review.items),
            invalid_count=invalid_count,
            refuted_count=refuted_count,
            coverage_gap_count=len(coverage_gaps) + required_evidence_gaps,
        )

    @staticmethod
    def _required_evidence_gaps(review: CodeReview) -> int:
        if review.verdict.value == "approved":
            return int(
                not any(
                    item.is_active and not item.is_blocking
                    for item in review.items
                )
            ) + int(not review.suggestions)
        return int(not any(item.is_open_blocking for item in review.items))
