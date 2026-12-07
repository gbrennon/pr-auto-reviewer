"""Review-item sufficiency evidence for a completed review attempt."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ReviewFindingSufficiency:
    """Describe accepted, invalid, refuted, and uncovered candidates."""

    accepted_count: int
    invalid_count: int
    refuted_count: int
    coverage_gap_count: int

    def __post_init__(self) -> None:
        """Reject negative candidate counts."""
        counts = (
            self.accepted_count,
            self.invalid_count,
            self.refuted_count,
            self.coverage_gap_count,
        )
        if any(count < 0 for count in counts):
            raise ValueError("Review-item counts must be non-negative")

    @property
    def reported_count(self) -> int:
        """Return the total number of reported candidates."""
        return self.accepted_count + self.invalid_count + self.refuted_count

    @property
    def is_complete(self) -> bool:
        """Return whether no candidate was refuted and coverage is complete."""
        return self.refuted_count == 0 and self.coverage_gap_count == 0

    @property
    def is_clean_refutation(self) -> bool:
        """Return whether every reported candidate was refuted."""
        return self.accepted_count == 0 and self.refuted_count > 0

    @property
    def requires_feedback(self) -> bool:
        """Return whether evidence requires bounded re-examination."""
        return self.coverage_gap_count > 0 or (
            self.refuted_count > 0 and self.accepted_count > 0
        )
