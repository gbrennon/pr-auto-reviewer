"""Typed signal for a durably checkpointed cooperative pause."""

from pr_auto_reviewer.domain.exceptions.domain_error import DomainError
from pr_auto_reviewer.domain.value_objects.review_checkpoint import ReviewCheckpoint
from pr_auto_reviewer.domain.value_objects.review_pause_outcome import (
    ReviewPauseOutcome,
)


class ReviewPauseRequestedError(DomainError):
    """Signal that review execution should return a pause outcome."""

    def __init__(
        self,
        checkpoint: ReviewCheckpoint,
        outcome: ReviewPauseOutcome,
    ) -> None:
        super().__init__(outcome.pause_reason)
        self.checkpoint = checkpoint
        self.outcome = outcome
