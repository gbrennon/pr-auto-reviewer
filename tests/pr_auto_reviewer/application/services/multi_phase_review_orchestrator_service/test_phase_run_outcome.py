"""Tests for _PhaseRunOutcome value object."""

from __future__ import annotations

from pr_auto_reviewer.application.services.phase_run_outcome import (
    _PhaseRunOutcome,
)
from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.issue_category import IssueCategory
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity
from pr_auto_reviewer.domain.value_objects.review_finding_sufficiency import (
    ReviewFindingSufficiency,
)
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict


class TestPhaseRunOutcome:
    """Validate behavior and property accessors on _PhaseRunOutcome."""

    def _create_review(self, items: tuple[ReviewFinding, ...] = ()) -> CodeReview:
        """Create a CodeReview for testing."""
        return CodeReview(
            verdict=ReviewVerdict.APPROVED,
            reason="All checks passed.",
            summary="Clean review.",
            items=list(items),
            model_used="test-model",
        )

    def _create_item(self, file_path: str = "src/main.py") -> ReviewFinding:
        """Create a single ReviewFinding for testing."""
        return ReviewFinding(
            file_path=file_path,
            line="10",
            severity=ItemSeverity.MAJOR,
            category=IssueCategory.BUG,
            description="Sample issue.",
        )

    def test_clean_refutation_delegates_to_sufficiency(self) -> None:
        outcome = _PhaseRunOutcome(
            review=self._create_review(),
            sufficiency=ReviewFindingSufficiency(
                accepted_count=0,
                invalid_count=0,
                refuted_count=3,
                coverage_gap_count=0,
            ),
        )

        assert outcome.reported_count == 3
        assert outcome.is_clean_refutation is True
        assert outcome.has_items is False
        assert outcome.requires_feedback is False

    def test_complete_clean_outcome_does_not_require_feedback(self) -> None:
        outcome = _PhaseRunOutcome(
            review=self._create_review(),
            sufficiency=ReviewFindingSufficiency(
                accepted_count=0,
                invalid_count=0,
                refuted_count=0,
                coverage_gap_count=0,
            ),
        )

        assert outcome.reported_count == 0
        assert outcome.is_clean_refutation is False
        assert outcome.has_items is False
        assert outcome.requires_feedback is False

    def test_partial_outcome_delegates_counts_and_feedback(self) -> None:
        item = self._create_item()
        outcome = _PhaseRunOutcome(
            review=self._create_review(items=(item,)),
            sufficiency=ReviewFindingSufficiency(
                accepted_count=1,
                invalid_count=0,
                refuted_count=2,
                coverage_gap_count=0,
            ),
        )

        assert outcome.reported_count == 3
        assert outcome.is_clean_refutation is False
        assert outcome.has_items is True
        assert outcome.requires_feedback is True
