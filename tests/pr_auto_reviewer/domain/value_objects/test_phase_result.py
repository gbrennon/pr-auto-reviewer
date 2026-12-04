from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.review_finding_rejection import (
    ReviewFindingRejection,
)
from pr_auto_reviewer.domain.value_objects.review_finding_rejection_kind import (
    ReviewFindingRejectionKind,
)


class TestPhaseResult:
    """Test phase-result rejection and coverage evidence."""

    def test_evidence_defaults_to_empty_tuples(self) -> None:
        result = PhaseResult(items=[])

        assert result.items == []
        assert result.read_file_paths == ()
        assert result.rejections == ()
        assert result.coverage_gaps == ()

    def test_evidence_preserves_structured_rejections_and_coverage_gaps(self) -> None:
        rejection = ReviewFindingRejection(
            raw_item_id="candidate-1",
            kind=ReviewFindingRejectionKind.INVALID_PATH,
            message="candidate lacked an anchor",
        )

        result = PhaseResult(
            items=[],
            rejections=(rejection,),
            coverage_gaps=("src/missing.py",),
        )

        assert result.rejections == (rejection,)
        assert result.coverage_gaps == ("src/missing.py",)
