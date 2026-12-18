"""PollingDaemonConfig - configuration for the polling daemon."""

from __future__ import annotations

from dataclasses import dataclass

from pr_auto_reviewer.domain.value_objects.review_time_policy import ReviewTimePolicy


@dataclass(frozen=True)
class PollingDaemonConfig:
    """Configuration for the polling daemon."""

    poll_interval_seconds: int
    review_max_duration_seconds: int = 600
    repos_filter: str | None = None
    run_once: bool = False
    repos_allow_list: tuple[str, ...] = ()
    force_pr: int | None = None
    platforms: tuple[str, ...] = ()

    @property
    def review_time_policy(self) -> ReviewTimePolicy:
        """Build the active-review policy from daemon settings."""
        return ReviewTimePolicy(
            poll_interval_seconds=self.poll_interval_seconds,
            threshold_seconds=self.review_max_duration_seconds,
        )
