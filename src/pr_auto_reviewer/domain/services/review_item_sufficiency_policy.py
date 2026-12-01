"""Policy for assessing review-item candidate sufficiency."""

from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.review_item_rejection import (
    ReviewItemRejection,
)
from pr_auto_reviewer.domain.value_objects.review_item_sufficiency import (
    ReviewItemSufficiency,
)


class ReviewItemSufficiencyPolicy:
    """Assess whether reported candidates survived validation and verification."""

    @staticmethod
    def assess(
        review: CodeReview,
        rejections: tuple[ReviewItemRejection, ...],
        coverage_gaps: tuple[str, ...],
    ) -> ReviewItemSufficiency:
        """Return sufficiency evidence for a review attempt."""
        invalid_count = sum(
            not rejection.requires_reexamination for rejection in rejections
        )
        refuted_count = sum(
            rejection.requires_reexamination for rejection in rejections
        )
        return ReviewItemSufficiency(
            accepted_count=len(review.items),
            invalid_count=invalid_count,
            refuted_count=refuted_count,
            coverage_gap_count=len(coverage_gaps),
        )
