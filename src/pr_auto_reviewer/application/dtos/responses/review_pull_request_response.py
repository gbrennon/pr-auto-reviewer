"""Primitive output data for a pull-request review attempt."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ReviewPullRequestResponse:
    """Describe whether a review was published and its duration."""

    duration_seconds: float | None
    reviewed: bool
