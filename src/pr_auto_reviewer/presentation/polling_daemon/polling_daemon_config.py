"""PollingDaemonConfig - configuration for the polling daemon."""

from __future__ import annotations

from dataclasses import dataclass

from pr_auto_reviewer.domain.value_objects.review_time_policy import ReviewTimePolicy


@dataclass(frozen=True)
class PollingDaemonConfig:
    """Configuration for the polling daemon."""

    poll_interval_seconds: int
    repos_filter: str | None
    run_once: bool
    repos_allow_list: tuple[str, ...] = ()
    force_pr: int | None = None
    platforms: tuple[str, ...] = ()

    @property
    def review_time_policy(self) -> ReviewTimePolicy:
        """Derive review timing from the configured polling interval."""
        return ReviewTimePolicy.from_poll_interval(self.poll_interval_seconds)
