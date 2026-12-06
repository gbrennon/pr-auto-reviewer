"""Encrypted SQLite pull-request repository."""

from __future__ import annotations

import json
from pathlib import Path

from ...domain.entities.pull_request import PullRequest
from ...domain.exceptions import RepositoryCorruptedError
from ...domain.value_objects.comment_id import CommentId
from ...domain.value_objects.pull_request_id import PullRequestId
from .json_file_pull_request_repository import JsonFilePullRequestRepository
from .sqlite_cipher import SqliteCipher
from .sqlite_database import SqliteDatabase


class SqlitePullRequestRepository(JsonFilePullRequestRepository):
    """Persist pull-request aggregates as encrypted SQLite payloads."""

    def __init__(self, database_path: str | Path, encryption_key: str) -> None:
        super().__init__(Path(database_path))
        self._database = SqliteDatabase(database_path)
        self._cipher = SqliteCipher(encryption_key)

    def _decode_payload(self, ciphertext: object) -> dict:
        if not isinstance(ciphertext, bytes):
            cause = TypeError("encrypted payload must be bytes")
            raise RepositoryCorruptedError(
                "Persisted SQLite payload is not valid encrypted data"
            ) from cause
        try:
            plaintext = self._cipher.decrypt(ciphertext)
        except TypeError as exc:
            raise RepositoryCorruptedError(
                "Persisted SQLite payload is not valid encrypted data"
            ) from exc
        try:
            raw = json.loads(plaintext)
        except json.JSONDecodeError as exc:
            raise RepositoryCorruptedError(
                "Persisted SQLite payload is not valid JSON"
            ) from exc
        if not isinstance(raw, dict):
            cause = TypeError("SQLite payload root must be an object")
            raise RepositoryCorruptedError(
                "Persisted SQLite payload must be a JSON object"
            ) from cause
        return raw

    def find(self, pr_id: PullRequestId) -> PullRequest | None:
        """Load one pull request by repository and number."""
        with self._database.connect() as connection:
            row = connection.execute(
                "SELECT payload FROM pull_requests WHERE repository = ? AND number = ?",
                (pr_id.repository, pr_id.number),
            ).fetchone()
        if row is None:
            return None
        raw = self._decode_payload(row[0])
        return self._deserialize_and_repair(pr_id, raw)

    def claim_comment(
        self, pr_id: PullRequestId, comment_id: CommentId
    ) -> PullRequest | None:
        """Atomically claim one unprocessed command comment in SQLite."""
        with self._database.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT payload FROM pull_requests "
                "WHERE repository = ? AND number = ?",
                (pr_id.repository, pr_id.number),
            ).fetchone()
            if row is None:
                connection.rollback()
                return None
            current = self._deserialize_and_repair(
                pr_id,
                self._decode_payload(row[0]),
                persist_repair=False,
            )
            if current.is_comment_processed(comment_id):
                connection.rollback()
                return None
            claimed = current.mark_comment_processed(comment_id)
            payload = json.dumps(self._serialize(claimed), ensure_ascii=False)
            connection.execute(
                "UPDATE pull_requests SET payload = ? "
                "WHERE repository = ? AND number = ?",
                (
                    self._cipher.encrypt(payload),
                    pr_id.repository,
                    pr_id.number,
                ),
            )
            connection.commit()
            return claimed


    def save(self, pr: PullRequest) -> None:
        """Encrypt and upsert one pull-request aggregate."""
        payload = json.dumps(self._serialize(pr), ensure_ascii=False)
        with self._database.connect() as connection:
            connection.execute(
                """
                INSERT INTO pull_requests(repository, number, payload)
                VALUES (?, ?, ?)
                ON CONFLICT(repository, number) DO UPDATE SET payload = excluded.payload
                """,
                (pr.id.repository, pr.id.number, self._cipher.encrypt(payload)),
            )
            connection.commit()

    def reset(self) -> None:
        """Delete all persisted pull-request aggregates."""
        with self._database.connect() as connection:
            connection.execute("DELETE FROM pull_requests")
            connection.commit()
