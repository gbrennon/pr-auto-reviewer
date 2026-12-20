from dataclasses import dataclass

from .review_pause import ReviewPause


@dataclass(frozen=True)
class ReviewExecutionResult:
    """Describe whether a review ran and how long its review phase took."""
    duration_seconds: float | None

    reviewed: bool
    pause: ReviewPause | None = None

    def __post_init__(self) -> None:
        """Require duration to exist exactly when a review was published."""
        if self.pause is not None and self.reviewed:
            raise ValueError("A paused review cannot be marked reviewed")
        if self.reviewed and self.duration_seconds is None:
            raise ValueError("A completed review requires a duration")
        if not self.reviewed and self.pause is None and self.duration_seconds is not None:
            raise ValueError("A skipped review cannot have a duration")
        if self.duration_seconds is not None and self.duration_seconds < 0:
            raise ValueError("Review duration cannot be negative")
