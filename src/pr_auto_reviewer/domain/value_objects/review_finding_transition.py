"""Immutable lifecycle transition for a review item."""

from __future__ import annotations

from dataclasses import dataclass

from .review_finding_status import ReviewFindingStatus


@dataclass(frozen=True)
class ReviewFindingTransition:
    """Record one observed review-item status transition."""

    from_status: ReviewFindingStatus | None
    to_status: ReviewFindingStatus
    commit_sha: str
    explanation: str

    def __post_init__(self) -> None:
        """Normalize status values at the domain boundary."""
        if self.from_status is not None:
            object.__setattr__(
                self, "from_status", ReviewFindingStatus(self.from_status)
            )
        object.__setattr__(self, "to_status", ReviewFindingStatus(self.to_status))
        commit_sha = str(self.commit_sha)
        if not commit_sha:
            raise ValueError("Review item transition commit SHA must be non-empty")
        object.__setattr__(self, "commit_sha", commit_sha)
