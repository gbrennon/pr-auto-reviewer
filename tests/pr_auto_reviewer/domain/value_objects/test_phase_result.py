from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.review_item_rejection import (
    ReviewItemRejection,
)
from pr_auto_reviewer.domain.value_objects.review_item_rejection_kind import (
    ReviewItemRejectionKind,
)


class TestPhaseResult:
    """Test phase result rejection evidence."""

    def test_evidence_collections_default_to_empty_immutable_values(self) -> None:
        result = PhaseResult(items=[])

        assert result.rejections == ()
        assert result.coverage_gaps == ()
        assert result.items == []
        assert result.read_file_paths == ()

    def test_evidence_collections_are_normalized_to_tuples(self) -> None:
        rejection = ReviewItemRejection(
            raw_item_id="candidate-1",
            kind=ReviewItemRejectionKind.INVALID_PATH,
            message="Path does not exist.",
        )

        result = PhaseResult(
            items=[],
            rejections=(rejection,),
            coverage_gaps=("src/main.py",),
        )

        assert result.rejections == (rejection,)
        assert result.coverage_gaps == ("src/main.py",)
