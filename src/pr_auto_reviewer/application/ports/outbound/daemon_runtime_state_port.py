"""DaemonRuntimeStatePort — outbound port for publishing and reading daemon telemetry."""

from __future__ import annotations

from typing import Protocol

from pr_auto_reviewer.domain.value_objects.daemon_runtime_status import (
    DaemonRuntimeStatus,
)
from pr_auto_reviewer.domain.value_objects.review_checkpoint import ReviewCheckpoint


class DaemonRuntimeStatePort(Protocol):
    """Outbound port for persisting and reading real-time daemon state."""

    def record_status(self, status: DaemonRuntimeStatus) -> None:
        """Atomically persist daemon status snapshot."""
        ...

    def read_status(self) -> DaemonRuntimeStatus | None:
        """Read and parse the current daemon status snapshot if present."""
        ...

    def clear(self) -> None:
        """Clear daemon state upon clean termination."""
        ...

    def save_checkpoint(self, checkpoint: ReviewCheckpoint) -> None:
        """Persist a resumable review checkpoint."""
        ...

    def read_checkpoint(
        self, repository: str, pr_number: int
    ) -> ReviewCheckpoint | None:
        """Read a checkpoint for one pull request."""
        ...

    def claim_checkpoint(
        self,
        repository: str,
        pr_number: int,
        head_sha: str,
        claimant_pid: int,
        cycle: int,
    ) -> ReviewCheckpoint | None:
        """Atomically claim a matching checkpoint for one polling cycle."""
        ...

    def clear_checkpoint(self, repository: str, pr_number: int, head_sha: str) -> None:
        """Delete a matching checkpoint after successful completion."""
        ...

    def release_checkpoint(
        self,
        repository: str,
        pr_number: int,
        head_sha: str,
        claimant_pid: int,
    ) -> None:
        """Release a matching live claim while retaining the checkpoint."""
        ...

    def list_checkpoints(self) -> tuple[ReviewCheckpoint, ...]:
        """Return all usable resumable review checkpoints."""
        ...
