"""Classification for candidates excluded from a review result."""

from __future__ import annotations

from dataclasses import dataclass

from .review_finding_rejection_kind import ReviewFindingRejectionKind


@dataclass(frozen=True)
class ReviewFindingRejection:
    """Retain candidate identity and the evidence for its rejection."""

    raw_item_id: str
    kind: ReviewFindingRejectionKind
    message: str

    @classmethod
    def verifier_refuted(cls, raw_item_id: str) -> ReviewFindingRejection:
        """Create evidence for a candidate rejected by verification."""
        return cls(
            raw_item_id=raw_item_id,
            kind=ReviewFindingRejectionKind.VERIFIER_REFUTED,
            message="Verifier refuted the candidate against source evidence.",
        )

    @property
    def requires_reexamination(self) -> bool:
        """Return whether the candidate requires another evidence pass."""
        return self.kind in {
            ReviewFindingRejectionKind.VERIFIER_REFUTED,
            ReviewFindingRejectionKind.COVERAGE_GAP,
        }
