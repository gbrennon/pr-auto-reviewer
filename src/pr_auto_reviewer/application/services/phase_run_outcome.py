"""_PhaseRunOutcome — result of one full phase sequence plus sufficiency evidence."""

from __future__ import annotations

from dataclasses import dataclass, field

from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.review_finding_sufficiency import (
    ReviewFindingSufficiency,
)


@dataclass(frozen=True)
class _PhaseRunOutcome:
    """Result of one full phase sequence plus sufficiency evidence."""

    review: CodeReview
    sufficiency: ReviewFindingSufficiency = field(
        default_factory=lambda: ReviewFindingSufficiency(
            accepted_count=0,
            invalid_count=0,
            refuted_count=0,
            coverage_gap_count=0,
        ),
    )

    @property
    def reported_count(self) -> int:
        """Return the number of candidates reported by the model."""
        return self.sufficiency.reported_count

    @property
    def is_clean_refutation(self) -> bool:
        """Return whether all reported candidates were rejected."""
        return self.sufficiency.is_clean_refutation

    @property
    def has_items(self) -> bool:
        """Return True if the review contains findings."""
        return bool(self.review.items)

    @property
    def requires_feedback(self) -> bool:
        """Return whether rejected candidates require feedback."""
        return self.sufficiency.requires_feedback
