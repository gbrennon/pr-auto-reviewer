"""Runtime control carried through one pull-request review."""

from __future__ import annotations

from dataclasses import dataclass

from .review_checkpoint import ReviewCheckpoint


@dataclass(frozen=True)
class ReviewExecutionControl:
    """Timing and checkpoint identity for one bounded review execution."""

    checkpoint_id: str
    repository: str
    pr_number: int
    head_sha: str
    review_session: str
    review_start_time: float
    active_elapsed_seconds: float
    segment_start_time: float
    threshold_seconds: int
    next_resume_cycle: int
    phase_name: str = ""
    phase_index: int = 0
    current_turn: int = 0
    checkpoint: ReviewCheckpoint | None = None
    claim_owner: str = ""
    resumed: bool = False

    @property
    def elapsed_seconds(self) -> float:
        """Return active time accumulated before the current segment."""
        return self.active_elapsed_seconds
