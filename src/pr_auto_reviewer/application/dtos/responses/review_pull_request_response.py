"""Primitive output data for a pull-request review attempt."""

from dataclasses import dataclass

from pr_auto_reviewer.domain.value_objects.review_pause import ReviewPause


@dataclass(frozen=True)
class ReviewPullRequestResponse:
    """Describe whether a review was published and its duration."""

    duration_seconds: float | None
    reviewed: bool
    pause: ReviewPause | None = None
