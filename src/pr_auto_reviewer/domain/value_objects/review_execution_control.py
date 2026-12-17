from dataclasses import dataclass

from .review_checkpoint import ReviewCheckpoint


@dataclass(frozen=True)
class ReviewExecutionControl:
    repository: str
    pr_number: int
    head_sha: str
    review_start_time: str
    poll_interval_seconds: int
    threshold_seconds: int
    current_cycle: int
    checkpoint: ReviewCheckpoint | None = None
    segment_start_time: str | None = None
    prior_active_elapsed_seconds: float = 0.0
