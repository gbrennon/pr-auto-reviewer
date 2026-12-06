"""Behavioral tests for encrypted SQLite persistence."""

import json
import sqlite3
from pathlib import Path

import pytest

from pr_auto_reviewer.domain import (
    CodeReview,
    CommentId,
    CommitSha,
    ItemSeverity,
    PullRequest,
    PullRequestId,
    ReviewFinding,
    ReviewVerdict,
)
from pr_auto_reviewer.domain.exceptions import RepositoryCorruptedError
from pr_auto_reviewer.infrastructure.persistence.sqlite_persistence import (
    EncryptedSqliteSecretStore,
    EncryptionKeyError,
    SqliteCipher,
    SqliteDatabase,
    SqlitePullRequestRepository,
)


class TestSqlitePersistence:
    """Verify review state and platform secrets are persisted safely."""

    def _pull_request(self) -> PullRequest:
        return PullRequest(
            id=PullRequestId(repository="owner/repo", number=42),
            title="Fix login bug",
            head_sha=CommitSha(value="abc123"),
        )

    def test_claim_comment_is_idempotent(self, tmp_path: Path) -> None:
        repository = SqlitePullRequestRepository(
            tmp_path / "state.sqlite3", "test-key",
        )
        pull_request = self._pull_request()
        repository.save(pull_request)

        claimed = repository.claim_comment(
            pull_request.id, CommentId(value="comment-1"),
        )

        assert claimed is not None
        assert CommentId(value="comment-1") in claimed.processed_comment_ids
        assert repository.claim_comment(
            pull_request.id, CommentId(value="comment-1"),
        ) is None

    def test_find_repairs_legacy_blank_finding_id(self, tmp_path: Path) -> None:
        database = tmp_path / "state.sqlite3"
        repository = SqlitePullRequestRepository(database, "test-key")
        finding = ReviewFinding(
            id="",
            severity=ItemSeverity.INFO,
            category="general",
            file_path=None,
            description="Legacy finding",
        )
        pull_request = PullRequest(
            id=PullRequestId(repository="owner/repo", number=42),
            title="Fix login bug",
            head_sha=CommitSha(value="abc123"),
            reviews=(
                CodeReview(
                    verdict=ReviewVerdict.APPROVED,
                    reason="Clean",
                    summary="No issues",
                    model_used="test",
                    items=[finding],
                ),
            ),
        )
        repository.save(pull_request)
        cipher = SqliteCipher("test-key")
        with SqliteDatabase(database).connect() as connection:
            row = connection.execute(
                "SELECT payload FROM pull_requests "
                "WHERE repository = ? AND number = ?",
                ("owner/repo", 42),
            ).fetchone()
            raw = json.loads(cipher.decrypt(row[0]))
            raw["reviews"][0]["items"][0]["id"] = ""
            connection.execute(
                "UPDATE pull_requests SET payload = ? "
                "WHERE repository = ? AND number = ?",
                (cipher.encrypt(json.dumps(raw)), "owner/repo", 42),
            )
            connection.commit()

        loaded = repository.find(pull_request.id)

        assert loaded is not None
        assert loaded.reviews[0].items[0].id

    def test_pull_request_round_trip_and_reset(self, tmp_path: Path) -> None:
        repository = SqlitePullRequestRepository(tmp_path / "state.sqlite3", "test-key")
        pull_request = self._pull_request()

        repository.save(pull_request)

        assert repository.find(pull_request.id) == pull_request
        repository.reset()
        assert repository.find(pull_request.id) is None

    def test_review_state_is_encrypted_at_rest(self, tmp_path: Path) -> None:
        database = tmp_path / "state.sqlite3"
        repository = SqlitePullRequestRepository(database, "test-key")
        pull_request = self._pull_request()

        repository.save(pull_request)

        with sqlite3.connect(database) as connection:
            raw = connection.execute(
                "SELECT payload FROM pull_requests"
            ).fetchone()[0]
        assert b"Fix login bug" not in raw
        assert b"abc123" not in raw

    def test_secret_store_overwrites_without_reading_metadata(self, tmp_path: Path) -> None:
        database = tmp_path / "secrets.sqlite3"
        store = EncryptedSqliteSecretStore(database, "test-key")

        store.set("GITHUB_MANAGER_TOKEN", "secret-token")
        store.set("GITHUB_MANAGER_TOKEN", "replacement-token")

        assert store.get("GITHUB_MANAGER_TOKEN") == "replacement-token"
        assert store.names() == ("GITHUB_MANAGER_TOKEN",)
        with sqlite3.connect(database) as connection:
            raw = connection.execute(
                "SELECT ciphertext FROM secrets"
            ).fetchone()[0]
        assert b"replacement-token" not in raw
        assert b"secret-token" not in raw

    def test_wrong_encryption_key_identifies_persisted_data_mismatch(
        self, tmp_path: Path,
    ) -> None:
        database = tmp_path / "secrets.sqlite3"
        EncryptedSqliteSecretStore(database, "test-key").set("TOKEN", "value")

        with pytest.raises(
            EncryptionKeyError,
            match="Configured encryption key could not decrypt persisted data",
        ):
            EncryptedSqliteSecretStore(database, "wrong-key").get("TOKEN")
    @pytest.mark.parametrize(
        "plaintext",
        (
            "not json",
            "[]",
            "{}",
            json.dumps(
                {
                    "title": "Corrupt",
                    "head_sha": "sha-1",
                    "reviews": [],
                    "lifecycles": [
                        {
                            "item_id": "item-1",
                            "status": "invalid",
                            "first_seen_sha": "sha-1",
                            "last_audited_sha": "sha-1",
                            "status_explanation": "",
                            "transitions": [],
                        }
                    ],
                }
            ),
        ),
    )
    def test_find_wraps_malformed_encrypted_payload(
        self, tmp_path: Path, plaintext: str
    ) -> None:
        database = tmp_path / "state.sqlite3"
        repository = SqlitePullRequestRepository(database, "test-key")
        pull_request = self._pull_request()
        repository.save(pull_request)
        cipher = SqliteCipher("test-key")

        with SqliteDatabase(database).connect() as connection:
            connection.execute(
                "UPDATE pull_requests SET payload = ? "
                "WHERE repository = ? AND number = ?",
                (cipher.encrypt(plaintext), "owner/repo", 42),
            )
            connection.commit()

        with pytest.raises(RepositoryCorruptedError) as exc_info:
            repository.find(pull_request.id)

        assert exc_info.value.__cause__ is not None

    def test_find_preserves_wrong_encryption_key_error(
        self, tmp_path: Path
    ) -> None:
        database = tmp_path / "state.sqlite3"
        pull_request = self._pull_request()
        SqlitePullRequestRepository(database, "test-key").save(pull_request)

        with pytest.raises(EncryptionKeyError):
            SqlitePullRequestRepository(database, "wrong-key").find(
                pull_request.id
            )


    def test_secret_store_validates_key_against_persisted_data(
        self, tmp_path: Path,
    ) -> None:
        database = tmp_path / "secrets.sqlite3"
        store = EncryptedSqliteSecretStore(database, "test-key")

        assert store.validate_key() is False
        store.set("TOKEN", "value")
        assert store.validate_key() is True

        with pytest.raises(EncryptionKeyError):
            EncryptedSqliteSecretStore(database, "wrong-key").validate_key()

    def test_storage_key_migration_reencrypts_state_and_secrets(
        self, tmp_path: Path,
    ) -> None:
        from pr_auto_reviewer.infrastructure.persistence.sqlite_persistence import (
            LEGACY_STORAGE_ENCRYPTION_KEY,
            SqliteStorageKeyMigrator,
        )

        state_database = tmp_path / "state.sqlite3"
        secrets_database = tmp_path / "secrets.sqlite3"
        pull_request = self._pull_request()
        SqlitePullRequestRepository(
            state_database, LEGACY_STORAGE_ENCRYPTION_KEY,
        ).save(pull_request)
        EncryptedSqliteSecretStore(
            secrets_database, LEGACY_STORAGE_ENCRYPTION_KEY,
        ).set("TOKEN", "value")

        assert SqliteStorageKeyMigrator(
            state_database, "configured-key",
        ).migrate()
        assert SqliteStorageKeyMigrator(
            secrets_database, "configured-key",
        ).migrate()

        assert SqlitePullRequestRepository(
            state_database, "configured-key",
        ).find(pull_request.id) == pull_request
        assert EncryptedSqliteSecretStore(
            secrets_database, "configured-key",
        ).get("TOKEN") == "value"

    def test_storage_key_migration_rejects_unknown_legacy_key(
        self, tmp_path: Path,
    ) -> None:
        from pr_auto_reviewer.infrastructure.persistence.sqlite_persistence import (
            LEGACY_STORAGE_ENCRYPTION_KEY,
            SqliteStorageKeyMigrator,
        )

        database = tmp_path / "state.sqlite3"
        pull_request = self._pull_request()
        SqlitePullRequestRepository(
            database, LEGACY_STORAGE_ENCRYPTION_KEY,
        ).save(pull_request)

        with pytest.raises(ValueError, match="decrypt"):
            SqliteStorageKeyMigrator(
                database, "configured-key", "wrong-legacy-key",
            ).migrate()

        assert SqlitePullRequestRepository(
            database, LEGACY_STORAGE_ENCRYPTION_KEY,
        ).find(pull_request.id) == pull_request
