"""Outbound port for resumable review checkpoints."""

from __future__ import annotations

from typing import Protocol

from pr_auto_reviewer.domain.value_objects.review_checkpoint import ReviewCheckpoint


class ReviewCheckpointStorePort(Protocol):
    """Persist and atomically claim review checkpoints."""

    def read_checkpoint(self, repository: str, pr_number: int) -> ReviewCheckpoint | None:
        """Read the checkpoint for one pull request."""
        ...

    def claim_checkpoint(
        self,
        checkpoint_id: str,
        owner: str | None = None,
        reclaim: bool = False,
    ) -> ReviewCheckpoint | None:
        """Atomically claim a checkpoint for one execution owner."""
        ...

    def reserve_checkpoint(
        self,
        checkpoint: ReviewCheckpoint,
        owner: str | None = None,
    ) -> ReviewCheckpoint | None:
        """Atomically create or claim a fresh checkpoint."""
        ...
    def save_checkpoint(
        self,
        checkpoint: ReviewCheckpoint,
        owner: str | None = None,
    ) -> None:
        """Persist the latest checkpoint when the owner still holds the claim."""
        ...

    def release_checkpoint(
        self,
        checkpoint_id: str,
        owner: str | None = None,
    ) -> None:
        """Release a failed execution claim without deleting its state."""
        ...

    def clear_checkpoint(
        self,
        repository: str,
        pr_number: int,
        head_sha: str,
        owner: str | None = None,
    ) -> None:
        """Delete a matching terminal checkpoint owned by this execution."""
        ...
