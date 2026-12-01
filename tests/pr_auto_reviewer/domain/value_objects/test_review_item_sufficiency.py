import pytest

from pr_auto_reviewer.domain.entities.review_item import ReviewItem
from pr_auto_reviewer.domain.services.review_item_sufficiency_policy import (
    ReviewItemSufficiencyPolicy,
)
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.review_item_rejection import (
    ReviewItemRejection,
)
from pr_auto_reviewer.domain.value_objects.review_item_rejection_kind import (
    ReviewItemRejectionKind,
)
from pr_auto_reviewer.domain.value_objects.review_item_sufficiency import (
    ReviewItemSufficiency,
)
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict


def _review(items: list[ReviewItem]) -> CodeReview:
    return CodeReview(
        items=items,
        verdict=ReviewVerdict.APPROVED,
        reason="Reviewed source.",
        summary="Review summary.",
        suggestions=[],
        praise=[],
        model_used="test",
    )


class TestReviewItemSufficiency:
    def test_invalid_candidates_do_not_require_feedback(self) -> None:
        rejection = ReviewItemRejection(
            raw_item_id="candidate-1",
            kind=ReviewItemRejectionKind.INVALID_PATH,
            message="Path does not exist.",
        )
        result = ReviewItemSufficiencyPolicy.assess(
            _review([]),
            (rejection,),
            (),
        )

        assert result.accepted_count == 0
        assert result.invalid_count == 1
        assert result.refuted_count == 0
        assert result.coverage_gap_count == 0
        assert result.is_complete
        assert not result.requires_feedback

    def test_refuted_candidates_require_feedback(self) -> None:
        rejection = ReviewItemRejection(
            raw_item_id="candidate-1",
            kind=ReviewItemRejectionKind.VERIFIER_REFUTED,
            message="Source contradicts the finding.",
        )
        result = ReviewItemSufficiencyPolicy.assess(
            _review([]),
            (rejection,),
            (),
        )

        assert result.refuted_count == 1
        assert result.is_clean_refutation
        assert result.requires_feedback

    def test_coverage_gaps_require_feedback(self) -> None:
        result = ReviewItemSufficiencyPolicy.assess(_review([]), (), ("src/a.py",))

        assert result.coverage_gap_count == 1
        assert result.requires_feedback
        assert not result.is_complete

    @pytest.mark.parametrize(
        "field",
        ["accepted_count", "invalid_count", "refuted_count", "coverage_gap_count"],
    )
    def test_negative_counts_are_rejected(self, field: str) -> None:
        values = {
            "accepted_count": 0,
            "invalid_count": 0,
            "refuted_count": 0,
            "coverage_gap_count": 0,
            field: -1,
        }

        with pytest.raises(ValueError):
            ReviewItemSufficiency(**values)
