"""Public outcome for a cooperatively paused review."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ReviewPauseOutcome:
    """Describe a durably checkpointed review pause."""

    repository: str
    pr_number: int
    head_sha: str
    review_start_time: str
    elapsed_seconds: float
    poll_interval_seconds: int
    threshold_seconds: int
    pause_reason: str
    phase_name: str
    phase_index: int
    completed_turn: int
    checkpoint_id: str
    checkpoint_state: str
    next_resume_cycle: int

    @property
    def elapsed_duration(self) -> float:
        """Return elapsed review time at the pause boundary."""
        return self.elapsed_seconds

    @property
    def checkpoint_identifier(self) -> str:
        """Return the persisted checkpoint identifier."""
        return self.checkpoint_id

    @property
    def next_eligible_cycle(self) -> int:
        """Return the next cycle eligible to resume this review."""
        return self.next_resume_cycle
