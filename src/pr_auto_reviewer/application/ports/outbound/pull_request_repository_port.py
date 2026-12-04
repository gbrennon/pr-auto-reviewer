"""PullRequestRepositoryPort — persistence port for the PullRequest aggregate."""

from __future__ import annotations

from typing import Protocol

from ....domain.entities.pull_request import PullRequest
from ....domain.value_objects.comment_id import CommentId
from ....domain.value_objects.pull_request_id import PullRequestId


class PullRequestRepositoryPort(Protocol):
    def find(self, pr_id: PullRequestId) -> PullRequest | None:
        ...

    def claim_comment(
        self, pr_id: PullRequestId, comment_id: CommentId
    ) -> PullRequest | None:
        """Atomically mark a command comment as processed.

        Return the claimed aggregate, or ``None`` when the pull request is
        missing or another worker already claimed the comment.
        """
        ...
    def save(self, pr: PullRequest) -> None:
        ...

    def reset(self) -> None:
        """Clear all persisted state (all reviewed PR records)."""
        ...
