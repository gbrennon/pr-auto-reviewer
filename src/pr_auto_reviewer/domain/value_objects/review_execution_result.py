from dataclasses import dataclass

from pr_auto_reviewer.domain.value_objects.review_pause_outcome import (
    ReviewPauseOutcome,
)


@dataclass(frozen=True)
class ReviewExecutionResult:
    """Describe whether a review ran, paused, or was skipped."""

    duration_seconds: float | None
    reviewed: bool
    pause: ReviewPauseOutcome | None = None

    def __post_init__(self) -> None:
        """Require duration and pause to match the execution state."""
        if self.duration_seconds is not None and self.duration_seconds < 0:
            raise ValueError("Review duration cannot be negative")
        if self.reviewed and self.duration_seconds is None:
            raise ValueError("A completed review requires a duration")
        if self.reviewed and self.pause is not None:
            raise ValueError("A completed review cannot have a pause")
        if (
            not self.reviewed
            and self.duration_seconds is None
            and self.pause is not None
        ):
            raise ValueError("A pause requires a duration")
        if (
            not self.reviewed
            and self.duration_seconds is not None
            and self.pause is None
        ):
            raise ValueError("An unreviewed duration requires a pause")
        if self.pause is not None and self.reviewed:
            raise ValueError("A paused result cannot be reviewed")
