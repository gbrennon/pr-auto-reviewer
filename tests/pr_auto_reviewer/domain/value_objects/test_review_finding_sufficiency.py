import pytest

from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.services.review_finding_sufficiency_policy import (
    ReviewFindingSufficiencyPolicy,
)
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.review_finding_rejection import (
    ReviewFindingRejection,
)
from pr_auto_reviewer.domain.value_objects.review_finding_rejection_kind import (
    ReviewFindingRejectionKind,
)
from pr_auto_reviewer.domain.value_objects.review_finding_sufficiency import (
    ReviewFindingSufficiency,
)
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict


def _review(items: list[ReviewFinding]) -> CodeReview:
    return CodeReview(
        items=items,
        verdict=ReviewVerdict.APPROVED,
        reason="Reviewed source.",
        summary="Review summary.",
        suggestions=[],
        praise=[],
        model_used="test",
    )


class TestReviewFindingSufficiency:
    def test_invalid_candidates_do_not_require_feedback(self) -> None:
        rejection = ReviewFindingRejection(
            raw_item_id="candidate-1",
            kind=ReviewFindingRejectionKind.INVALID_PATH,
            message="Path does not exist.",
        )
        result = ReviewFindingSufficiencyPolicy.assess(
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

    def test_all_refuted_candidates_do_not_require_feedback(self) -> None:
        result = ReviewFindingSufficiency(
            accepted_count=0,
            invalid_count=0,
            refuted_count=1,
            coverage_gap_count=0,
        )

        assert result.is_clean_refutation
        assert not result.requires_feedback

    def test_clean_refutation_policy_does_not_require_feedback(self) -> None:
        rejection = ReviewFindingRejection(
            raw_item_id="candidate-1",
            kind=ReviewFindingRejectionKind.VERIFIER_REFUTED,
            message="Source contradicts the finding.",
        )
        result = ReviewFindingSufficiencyPolicy.assess(
            _review([]),
            (rejection,),
            (),
        )

        assert result.refuted_count == 1
        assert result.is_clean_refutation
        assert not result.requires_feedback

    def test_coverage_gaps_require_feedback(self) -> None:
        result = ReviewFindingSufficiencyPolicy.assess(_review([]), (), ("src/a.py",))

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
            ReviewFindingSufficiency(**values)
