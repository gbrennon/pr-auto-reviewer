"""JsonFilePullRequestRepository — persistence adapter for PullRequest aggregate.

Implements PullRequestRepositoryPort. Replaces the STATE_FILE bash script approach
with atomic writes and structured deserialization.
"""

import fcntl
import json
import logging
import os
import tempfile
from dataclasses import replace
from pathlib import Path

from ...application.ports.outbound.pull_request_repository_port import (
    PullRequestRepositoryPort,
)
from ...domain.entities.pull_request import PullRequest
from ...domain.exceptions import DomainError, RepositoryCorruptedError
from ...domain.services.review_finding_factory import ReviewFindingFactory
from ...domain.value_objects.code_review import CodeReview
from ...domain.value_objects.comment_id import CommentId
from ...domain.value_objects.commit_sha import CommitSha
from ...domain.value_objects.pull_request_id import PullRequestId
from ...domain.value_objects.review_finding_lifecycle import ReviewFindingLifecycle
from .code_review_codec import CodeReviewCodec
from .review_finding_lifecycle_codec import ReviewFindingLifecycleCodec
from .state_key import StateKey

logger = logging.getLogger(__name__)

_STATE_KEY_SEPARATOR = "/"


class JsonFilePullRequestRepository(PullRequestRepositoryPort):
    """Serialize and deserialize the PullRequest aggregate to a local JSON file.

    Atomic writes: writes to a .tmp sibling file, then os.replace() to avoid
    partial writes on crash.
    """

    def __init__(self, file_path: str | Path) -> None:
        self._file_path = Path(file_path)
        self._code_review_codec = CodeReviewCodec()
        self._lifecycle_codec = ReviewFindingLifecycleCodec()

    def find(self, pr_id: PullRequestId) -> PullRequest | None:
        data = self._load()
        reviewed = data.get("reviewed", {})

        key = StateKey.of(pr_id)
        raw = reviewed.get(key)
        if raw is None:
            return None

        return self._deserialize_and_repair(pr_id, raw)

    def _deserialize_and_repair(
        self,
        pr_id: PullRequestId,
        raw: dict,
        *,
        persist_repair: bool = True,
    ) -> PullRequest:
        try:
            if not isinstance(raw, dict):
                raise TypeError("pull request payload must be an object")
            needs_repair = self._needs_finding_id_repair(raw)
            loaded = self._deserialize(
                pr_id, raw, allow_empty_ids=needs_repair
            )
            if not needs_repair:
                return loaded

            repaired = replace(
                loaded,
                reviews=tuple(
                    ReviewFindingFactory.ensure_unique_ids(review)
                    for review in loaded.reviews
                ),
            )
            if persist_repair:
                self.save(repaired)
            return repaired
        except RepositoryCorruptedError:
            raise
        except (
            AttributeError,
            DomainError,
            IndexError,
            KeyError,
            TypeError,
            ValueError,
        ) as exc:
            raise RepositoryCorruptedError(
                f"Persisted pull request is malformed: {exc}"
            ) from exc

    def _needs_finding_id_repair(self, raw: dict) -> bool:
        return any(
            isinstance(review, dict)
            and isinstance(item, dict)
            and (
                not isinstance(item.get("id"), str)
                or not item["id"].strip()
            )
            for review in raw.get("reviews", [])
            for collection in ("items", "suggestions", "praise")
            for item in review.get(collection, [])
        )

    def claim_comment(
        self, pr_id: PullRequestId, comment_id: CommentId
    ) -> PullRequest | None:
        """Atomically claim one unprocessed command comment."""
        self._file_path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self._file_path.with_name(f"{self._file_path.name}.lock")
        with lock_path.open("a+", encoding="utf-8") as lock_file:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            try:
                data = self._load()
                raw = data.get("reviewed", {}).get(StateKey.of(pr_id))
                if raw is None:
                    return None
                current = self._deserialize_and_repair(pr_id, raw)
                if current.is_comment_processed(comment_id):
                    return None
                claimed = current.mark_comment_processed(comment_id)
                data.setdefault("reviewed", {})[StateKey.of(pr_id)] = (
                    self._serialize(claimed)
                )
                self._save(data)
                return claimed
            finally:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


    def save(self, pr: PullRequest) -> None:
        data = self._load()
        reviewed = data.setdefault("reviewed", {})

        key = StateKey.of(pr.id)
        reviewed[key] = self._serialize(pr)

        self._save(data)

    def reset(self) -> None:
        """Clear all persisted state by deleting and recreating the file."""
        logger.info("Resetting state file %s", self._file_path)
        if self._file_path.exists():
            self._file_path.unlink()
        self._file_path.parent.mkdir(parents=True, exist_ok=True)
        self._file_path.write_text('{"reviewed":{}}')

    def _load(self) -> dict:
        if not self._file_path.exists():
            return {"reviewed": {}}
        try:
            with open(self._file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                raise TypeError("state root must be an object")
            if not isinstance(data.get("reviewed"), dict):
                raise TypeError("state reviewed field must be an object")
            return data
        except (json.JSONDecodeError, OSError, TypeError, UnicodeError) as exc:
            raise RepositoryCorruptedError(
                f"State file {self._file_path} is corrupted or unreadable"
            ) from exc

    def _deserialize(
        self, pr_id: PullRequestId, raw: dict, *, allow_empty_ids: bool = False
    ) -> PullRequest:
        try:
            if not isinstance(raw, dict):
                raise TypeError("pull request payload must be an object")
            reviews_raw = self._list_field(raw, "reviews")
            reviews: tuple[CodeReview, ...] = tuple(
                self._code_review_codec.deserialize(
                    review, allow_empty_ids=allow_empty_ids
                )
                for review in reviews_raw
            )
            unresolved_ids = self._string_set(raw, "unresolved_blocking_ids")
            created_issue_item_ids = self._string_set(
                raw, "created_issue_item_ids"
            )
            dismissed_item_ids = self._string_set(raw, "dismissed_item_ids")
            lifecycles_raw = self._list_field(raw, "lifecycles")
            lifecycles: tuple[ReviewFindingLifecycle, ...] = tuple(
                self._lifecycle_codec.deserialize(raw_lifecycle)
                for raw_lifecycle in lifecycles_raw
            )
            processed_ids = frozenset(
                CommentId(comment_id)
                for comment_id in self._string_list(
                    raw, "processed_comment_ids"
                )
            )
            title = raw.get("title", "")
            if not isinstance(title, str):
                raise TypeError("title must be a string")
            is_draft = raw.get("is_draft", False)
            if not isinstance(is_draft, bool):
                raise TypeError("is_draft must be a boolean")
            last_reviewed_at = raw.get("last_reviewed_at")
            if last_reviewed_at is not None and not isinstance(
                last_reviewed_at, str
            ):
                raise TypeError("last_reviewed_at must be a string or null")
            last_platform_review_dismissed = raw.get(
                "last_platform_review_dismissed", False
            )
            if not isinstance(last_platform_review_dismissed, bool):
                raise TypeError(
                    "last_platform_review_dismissed must be a boolean"
                )
            return PullRequest(
                id=pr_id,
                title=title,
                head_sha=CommitSha(raw.get("head_sha", "")),
                unresolved_blocking_ids=unresolved_ids,
                created_issue_item_ids=created_issue_item_ids,
                dismissed_item_ids=dismissed_item_ids,
                last_reviewed_at=last_reviewed_at,
                is_draft=is_draft,
                reviews=reviews,
                processed_comment_ids=processed_ids,
                last_review_request_event_id=raw.get(
                    "last_review_request_event_id"
                ),
                last_platform_review_id=raw.get("last_platform_review_id"),
                last_platform_review_dismissed=last_platform_review_dismissed,
                last_inconclusive_sha=(
                    CommitSha(raw["last_inconclusive_sha"])
                    if raw.get("last_inconclusive_sha")
                    else None
                ),
                last_command_checked_at=raw.get("last_command_checked_at"),
                lifecycles=lifecycles,
            ).with_derived_lifecycles()
        except RepositoryCorruptedError:
            raise
        except (
            AttributeError,
            DomainError,
            IndexError,
            KeyError,
            TypeError,
            ValueError,
        ) as exc:
            raise RepositoryCorruptedError(
                f"Persisted pull request is malformed: {exc}"
            ) from exc

    def _list_field(self, raw: dict, field: str) -> list:
        value = raw.get(field, [])
        if not isinstance(value, list):
            raise TypeError(f"{field} must be a list")
        return value

    def _string_list(self, raw: dict, field: str) -> list[str]:
        values = self._list_field(raw, field)
        if not all(isinstance(value, str) for value in values):
            raise TypeError(f"{field} must contain only strings")
        return values

    def _string_set(self, raw: dict, field: str) -> frozenset[str]:
        return frozenset(self._string_list(raw, field))

    def _save(self, data: dict) -> None:
        self._file_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_fd, tmp_path = tempfile.mkstemp(
            suffix=".tmp",
            prefix=self._file_path.name,
            dir=self._file_path.parent,
        )
        try:
            with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            os.replace(tmp_path, self._file_path)
        except BaseException:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
            raise

    def _serialize(self, pr: PullRequest) -> dict:

        return {
            "title": pr.title,
            "head_sha": str(pr.head_sha),
            "is_draft": pr.is_draft,
            "reviews": [self._code_review_codec.serialize(r) for r in pr.reviews],
            "lifecycles": [
                self._lifecycle_codec.serialize(lifecycle)
                for lifecycle in pr.lifecycles
            ],
            "unresolved_blocking_ids": sorted(pr.unresolved_blocking_ids),
            "created_issue_item_ids": sorted(pr.created_issue_item_ids),
            "dismissed_item_ids": sorted(pr.dismissed_item_ids),
            "last_reviewed_at": pr.last_reviewed_at,
            "processed_comment_ids": sorted(
                str(c) for c in pr.processed_comment_ids
            ),
            "last_review_request_event_id": pr.last_review_request_event_id,
            "last_platform_review_id": pr.last_platform_review_id,
            "last_platform_review_dismissed": pr.last_platform_review_dismissed,
            "last_inconclusive_sha": (
                str(pr.last_inconclusive_sha)
                if pr.last_inconclusive_sha is not None
                else None
            ),
            "last_command_checked_at": pr.last_command_checked_at,
        }
