"""Tests for JsonFilePullRequestRepository — persistence adapter TDD.

Covers:
- find / save round-trip
- missing key → None
- atomic writes (tmp + os.replace)
- RepositoryCorruptedError on malformed JSON
- full aggregate serialization (reviews, items, processed_comment_ids)
"""

import json
import os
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
    ReviewFindingStatus,
    ReviewVerdict,
)
from pr_auto_reviewer.domain.exceptions import RepositoryCorruptedError
from pr_auto_reviewer.infrastructure.persistence.json_file_pull_request_repository import (
    JsonFilePullRequestRepository,
)


class TestJsonFilePullRequestRepository:
    """Complex TDD test suite for the JSON file persistence adapter."""

    def _repo(self, tmp_path: Path) -> JsonFilePullRequestRepository:
        return JsonFilePullRequestRepository(tmp_path / "state.json")

    def _pr(self,
        repo: str = "owner/repo",
        number: int = 42,
        title: str = "Fix login bug",
        sha: str = "abc1234",
        is_draft: bool = False,
        reviews: tuple[CodeReview, ...] = (),
        processed_comment_ids: frozenset[CommentId] = frozenset(),
        unresolved_blocking_ids: frozenset[str] = frozenset(),
        created_issue_item_ids: frozenset[str] = frozenset(),
        dismissed_item_ids: frozenset[str] = frozenset(),
        last_reviewed_at: str | None = None,
    ) -> PullRequest:
        return PullRequest(
            id=PullRequestId(repository=repo, number=number),
            title=title,
            head_sha=CommitSha(value=sha),
            is_draft=is_draft,
            reviews=reviews,
            processed_comment_ids=processed_comment_ids,
            unresolved_blocking_ids=unresolved_blocking_ids,
            created_issue_item_ids=created_issue_item_ids,
            dismissed_item_ids=dismissed_item_ids,
            last_reviewed_at=last_reviewed_at,
        )

    def _review(self,
        verdict: ReviewVerdict = ReviewVerdict.CHANGES_REQUESTED,
        summary: str = "Security issue found",
        model_used: str = "code-review",
        items: list[ReviewFinding] | None = None,
    ) -> CodeReview:
        return CodeReview(
            verdict=verdict,
            summary=summary,
            model_used=model_used,
            items=items or [],
            reason="test reason",
        )

    @classmethod
    def _item(cls,
        item_id: str = "id-1",
        severity: ItemSeverity = ItemSeverity.MAJOR,
        category: str = "security",
        file_path: str = "src/auth.py",
        description: str = "Missing input validation",
        line: str = "",
        current_code: str = "",
        suggested_fix: str = "",
    ) -> ReviewFinding:
        return ReviewFinding(
            id=item_id,
            severity=severity,
            category=category,
            file_path=file_path,
            description=description,
            line=line,
            current_code=current_code,
            suggested_fix=suggested_fix,
        )

    def test_praise_survives_save_and_find_round_trip(
        self, tmp_path: Path
    ) -> None:
        repo = self._repo(tmp_path)
        review = CodeReview(
            verdict=ReviewVerdict.APPROVED,
            summary="LGTM",
            reason="clean",
            model_used="code-review",
            items=[],
            suggestions=[self._item(item_id="s1", description="Extract helper")],
            praise=[
                self._item(
                    item_id="p1",
                    category="general",
                    file_path="src/auth.py",
                    description="Thorough input validation",
                )
            ],
        )
        pr = self._pr(reviews=(review,))
        repo.save(pr)
        found = repo.find(pr.id)
        assert found is not None
        saved = found.reviews[0]
        assert [p.description for p in saved.praise] == [
            "Thorough input validation"
        ]
        assert saved.praise[0].file_path == "src/auth.py"
        assert [s.description for s in saved.suggestions] == ["Extract helper"]

    def test_find_returns_none_when_file_does_not_exist(self, tmp_path: Path) -> None:
        repo = self._repo(tmp_path)
        result = repo.find(PullRequestId(repository="owner/repo", number=1))
        assert result is None

    def test_find_returns_none_when_key_missing(self, tmp_path: Path) -> None:
        repo = self._repo(tmp_path)
        repo.save(self._pr(repo="owner/repo", number=1))
        result = repo.find(PullRequestId(repository="owner/repo", number=99))
        assert result is None

    def test_save_and_find_minimal_pr(self, tmp_path: Path) -> None:
        repo = self._repo(tmp_path)
        pr = self._pr()
        repo.save(pr)
        found = repo.find(pr.id)
        assert found is not None
        assert found.id == pr.id
        assert found.title == pr.title
        assert found.head_sha == pr.head_sha
        assert found.processed_comment_ids == frozenset()
        assert found.unresolved_blocking_ids == frozenset()

    def test_claim_comment_is_idempotent(self, tmp_path: Path) -> None:
        repo = self._repo(tmp_path)
        pull_request = self._pr(repo="owner/repo", number=1)
        repo.save(pull_request)

        claimed = repo.claim_comment(
            pull_request.id, CommentId(value="comment-1"),
        )

        assert claimed is not None
        assert CommentId(value="comment-1") in claimed.processed_comment_ids
        assert repo.claim_comment(
            pull_request.id, CommentId(value="comment-1"),
        ) is None

    def test_platform_review_status_round_trips(self, tmp_path: Path) -> None:
        repo = self._repo(tmp_path)
        pr = PullRequest(
            id=PullRequestId(repository="owner/repo", number=42),
            title="Fix login bug",
            head_sha=CommitSha(value="abc1234"),
            last_platform_review_id=7,
            last_platform_review_dismissed=True,
        )

        repo.save(pr)

        found = repo.find(pr.id)
        assert found is not None
        assert found.last_platform_review_id == 7
        assert found.last_platform_review_dismissed is True

    def test_inconclusive_review_status_round_trips(self, tmp_path: Path) -> None:
        repo = self._repo(tmp_path)
        pr = PullRequest(
            id=PullRequestId(repository="owner/repo", number=42),
            title="Fix login bug",
            head_sha=CommitSha(value="abc1234"),
        ).record_inconclusive_review(CommitSha(value="abc1234"))

        repo.save(pr)

        found = repo.find(pr.id)
        assert found is not None
        assert found.last_inconclusive_sha == CommitSha(value="abc1234")

    def test_save_and_find_full_aggregate(self, tmp_path: Path) -> None:
        repo = self._repo(tmp_path)
        review = self._review(
            verdict=ReviewVerdict.APPROVED,
            summary="LGTM",
            model_used="llama3",
            items=[
                self._item(
                    item_id="id-1",
                    severity=ItemSeverity.CRITICAL,
                    line="42",
                    current_code="value = source.value",
                    suggested_fix="value = source.get_value()",
                ),
                self._item(
                    item_id="id-2",
                    severity=ItemSeverity.MINOR,
                    category="style",
                    file_path="src/main.py",
                    description="Trailing whitespace",
                ),
            ],
        )
        pr = self._pr(
            is_draft=True,
            reviews=(review,),
            processed_comment_ids=frozenset({CommentId("101"), CommentId("204")}),
            unresolved_blocking_ids=frozenset({"a3f2", "b7d1"}),
            created_issue_item_ids=frozenset({"suggestion-1", "suggestion-2"}),
            last_reviewed_at="2025-06-01T12:00:00Z",
        )
        repo.save(pr)
        found = repo.find(pr.id)
        assert found is not None
        assert found.is_draft is True
        assert len(found.reviews) == 1
        saved_review = found.reviews[0]
        assert saved_review.verdict == ReviewVerdict.APPROVED
        assert saved_review.summary == "LGTM"
        assert saved_review.model_used == "llama3"
        assert len(saved_review.items) == 2
        assert saved_review.items[0].severity == ItemSeverity.CRITICAL
        assert saved_review.items[1].file_path == "src/main.py"
        assert found.processed_comment_ids == frozenset(
            {CommentId("101"), CommentId("204")}
        )
        assert found.last_reviewed_at == "2025-06-01T12:00:00Z"
        assert found.unresolved_blocking_ids == frozenset({"a3f2", "b7d1"})
        assert found.created_issue_item_ids == frozenset(
            {"suggestion-1", "suggestion-2"}
        )

    def test_atomic_write_leaves_no_tmp_files(self, tmp_path: Path) -> None:
        repo = self._repo(tmp_path)
        repo.save(self._pr())
        tmp_files = list(tmp_path.glob("*.tmp*"))
        assert tmp_files == []

    def test_atomic_write_replaces_existing_file(self, tmp_path: Path) -> None:
        repo = self._repo(tmp_path)
        pr1 = self._pr(number=1, title="First")
        pr2 = self._pr(number=2, title="Second")
        repo.save(pr1)
        repo.save(pr2)
        assert repo.find(pr1.id) is not None
        assert repo.find(pr2.id) is not None
        data = json.loads((tmp_path / "state.json").read_text())
        assert len(data["reviewed"]) == 2

    def test_find_raises_on_malformed_json(self, tmp_path: Path) -> None:
        state_file = tmp_path / "state.json"
        state_file.write_text("not json at all {{{", encoding="utf-8")
        repo = JsonFilePullRequestRepository(state_file)
        with pytest.raises(RepositoryCorruptedError):
            repo.find(PullRequestId(repository="owner/repo", number=1))

    def test_find_raises_on_json_decode_error(self, tmp_path: Path) -> None:
        state_file = tmp_path / "state.json"
        state_file.write_text('{"reviewed": {"broken": ', encoding="utf-8")
        repo = JsonFilePullRequestRepository(state_file)
        with pytest.raises(RepositoryCorruptedError):
            repo.find(PullRequestId(repository="owner/repo", number=1))
    @pytest.mark.parametrize(
        "corruption",
        (
            "root_list",
            "reviewed_list",
            "record_list",
            "reviews_dict",
            "lifecycles_dict",
            "lifecycle_list_entry",
            "lifecycle_status",
            "transition_status",
            "missing_head_sha",
        ),
    )
    def test_find_wraps_malformed_schema_and_lifecycle_payloads(
        self, tmp_path: Path, corruption: str
    ) -> None:
        repo = self._repo(tmp_path)
        pull_request = self._pr()
        repo.save(pull_request)
        state_file = tmp_path / "state.json"
        payload = json.loads(state_file.read_text(encoding="utf-8"))
        record = payload["reviewed"]["owner/repo/42"]

        if corruption == "root_list":
            payload = []
        elif corruption == "reviewed_list":
            payload["reviewed"] = []
        elif corruption == "record_list":
            payload["reviewed"]["owner/repo/42"] = []
        elif corruption == "reviews_dict":
            record["reviews"] = {}
        elif corruption == "lifecycles_dict":
            record["lifecycles"] = {}
        elif corruption == "lifecycle_list_entry":
            record["lifecycles"] = [[]]
        elif corruption == "lifecycle_status":
            record["lifecycles"] = [
                {
                    "item_id": "item-1",
                    "status": "invalid",
                    "first_seen_sha": "sha-1",
                    "last_audited_sha": "sha-1",
                    "status_explanation": "",
                    "transitions": [],
                }
            ]
        elif corruption == "transition_status":
            record["lifecycles"] = [
                {
                    "item_id": "item-1",
                    "status": "created",
                    "first_seen_sha": "sha-1",
                    "last_audited_sha": "sha-1",
                    "status_explanation": "",
                    "transitions": [
                        {
                            "from_status": None,
                            "to_status": "invalid",
                            "commit_sha": "sha-1",
                            "explanation": "",
                        }
                    ],
                }
            ]
        else:
            del record["head_sha"]

        state_file.write_text(json.dumps(payload), encoding="utf-8")

        with pytest.raises(RepositoryCorruptedError) as exc_info:
            repo.find(pull_request.id)

        assert exc_info.value.__cause__ is not None


    def test_multiple_prs_do_not_clobber_each_other(self, tmp_path: Path) -> None:
        repo = self._repo(tmp_path)
        pr_a = self._pr(repo="owner/a", number=1, title="A")
        pr_b = self._pr(repo="owner/b", number=2, title="B", sha="def567")
        repo.save(pr_a)
        repo.save(pr_b)
        found_a = repo.find(pr_a.id)
        found_b = repo.find(pr_b.id)
        assert found_a is not None and found_a.title == "A"
        assert found_b is not None and found_b.title == "B"

    def test_update_existing_pr_overwrites_previous(self, tmp_path: Path) -> None:
        repo = self._repo(tmp_path)
        pr = self._pr(number=1, title="Old", sha="s1")
        repo.save(pr)
        updated = pr.add_review(
            self._review(verdict=ReviewVerdict.CHANGES_REQUESTED, summary="Reviewed"),
            CommitSha(value="s2"),
        )
        repo.save(updated)
        found = repo.find(pr.id)
        assert found is not None
        assert found.head_sha == CommitSha(value="s2")
        assert len(found.reviews) == 1

    def test_file_schema_matches_spec(self, tmp_path: Path) -> None:
        repo = self._repo(tmp_path)
        review = self._review(
            items=[self._item(item_id="id-1", severity=ItemSeverity.MAJOR)],
        )
        pr = self._pr(
            reviews=(review,),
            processed_comment_ids=frozenset({CommentId("42")}),
            unresolved_blocking_ids=frozenset({"a3f2"}),
            created_issue_item_ids=frozenset({"suggestion-1"}),
            dismissed_item_ids=frozenset({"dismissed-1"}),
            last_reviewed_at="2025-06-01T12:00:00Z",
        )
        repo.save(pr)
        raw = json.loads((tmp_path / "state.json").read_text())
        assert "reviewed" in raw
        entry = raw["reviewed"]["owner/repo/42"]
        assert entry["title"] == "Fix login bug"
        assert entry["head_sha"] == "abc1234"
        assert entry["is_draft"] is False
        assert entry["reviews"][0]["verdict"] == "changes_requested"
        assert entry["reviews"][0]["items"][0]["severity"] == "major"
        assert entry["processed_comment_ids"] == ["42"]
        assert entry["last_reviewed_at"] == "2025-06-01T12:00:00Z"
        assert entry["unresolved_blocking_ids"] == ["a3f2"]
        assert entry["created_issue_item_ids"] == ["suggestion-1"]
        assert entry["dismissed_item_ids"] == ["dismissed-1"]

    def test_find_raises_on_os_error(self, tmp_path: Path, monkeypatch) -> None:
        state_file = tmp_path / "state.json"
        state_file.write_text('{"reviewed": {}}', encoding="utf-8")
        repo = JsonFilePullRequestRepository(state_file)

        def _bad_open(*args, **kwargs):
            raise OSError("disk failure")

        monkeypatch.setattr("builtins.open", _bad_open)
        with pytest.raises(RepositoryCorruptedError):
            repo.find(PullRequestId(repository="owner/repo", number=1))

    def test_save_cleans_up_tmp_on_write_failure(self, tmp_path: Path, monkeypatch) -> None:
        repo = self._repo(tmp_path)
        call_count = {"n": 0}

        original_fdopen = os.fdopen

        def _failing_fdopen(*args, **kwargs):
            call_count["n"] += 1
            if call_count["n"] == 1:
                raise OSError("write failure")
            return original_fdopen(*args, **kwargs)

        monkeypatch.setattr(os, "fdopen", _failing_fdopen)
        with pytest.raises(OSError):
            repo.save(self._pr())
        assert list(tmp_path.glob("*.tmp*")) == []

    def test_reset_clears_all_reviewed_state(self, tmp_path: Path) -> None:
        repo = self._repo(tmp_path)
        repo.save(self._pr())
        assert repo.find(self._pr().id) is not None

        repo.reset()

        assert repo.find(self._pr().id) is None

    def test_reset_restores_empty_state_file(self, tmp_path: Path) -> None:
        repo = self._repo(tmp_path)
        repo.save(self._pr())

        repo.reset()

        raw = json.loads((tmp_path / "state.json").read_text())
        assert raw == {"reviewed": {}}

    def test_serializes_and_deserializes_suggestions(self, tmp_path: Path) -> None:
        repo = self._repo(tmp_path)
        item = ReviewFinding(
            severity=ItemSeverity.CRITICAL,
            category="bug",
            file_path="src/a.py",
            description="Bug found",
            id="item-1",
        )
        suggestion = ReviewFinding(
            severity=ItemSeverity.INFO,
            category="design",
            file_path="src/b.py",
            description="Design suggestion",
            id="sugg-1",
        )
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="Found issues",
            summary="Summary",
            model_used="model",
            items=[item],
            suggestions=[suggestion],
        )
        pr = self._pr(reviews=(review,))
        repo.save(pr)

        loaded = repo.find(pr.id)
        assert loaded is not None
        assert len(loaded.reviews) == 1
        loaded_review = loaded.reviews[0]
        assert len(loaded_review.items) == 1
        assert loaded_review.items[0].id == "item-1"
        assert len(loaded_review.suggestions) == 1
        assert loaded_review.suggestions[0].id == "sugg-1"
        assert loaded_review.suggestions[0].description == "Design suggestion"

    def test_deserializes_review_without_suggestions_key_as_corruption(
        self, tmp_path: Path
    ) -> None:
        state_file = tmp_path / "state.json"
        old_raw = {
            "reviewed": {
                "owner/repo/42": {
                    "title": "Old PR",
                    "head_sha": "abc1234",
                    "is_draft": False,
                    "reviews": [
                        {
                            "verdict": "approved",
                            "summary": "Looks good",
                            "model_used": "test-model",
                            "reason": "All passed",
                            "items": [
                                {
                                    "id": "i1",
                                    "severity": "info",
                                    "category": "general",
                                    "file_path": None,
                                    "description": "Notice",
                                }
                            ],
                        }
                    ],
                    "unresolved_blocking_ids": [],
                    "last_reviewed_at": None,
                    "processed_comment_ids": [],
                }
            }
        }
        state_file.write_text(json.dumps(old_raw))
        repo = self._repo(tmp_path)

        with pytest.raises(RepositoryCorruptedError):
            repo.find(PullRequestId(repository="owner/repo", number=42))

    def test_dismissal_state_round_trips_without_mutating_review_history(
        self, tmp_path: Path
    ) -> None:
        """Persisted dismissal IDs derive status while history stays open."""
        repo = self._repo(tmp_path)
        item = self._item(item_id="item-1", severity=ItemSeverity.MINOR)
        review = self._review(items=[item])
        pr = self._pr(reviews=(review,), dismissed_item_ids=frozenset({"item-1"}))

        repo.save(pr)
        loaded = repo.find(pr.id)

        assert loaded is not None
        assert loaded.dismissed_item_ids == frozenset({"item-1"})
        assert loaded.reviews[0].items[0].status is ReviewFindingStatus.OPEN
        assert loaded.latest_review_findings()[0].status is ReviewFindingStatus.DISMISSED

    def test_legacy_state_without_dismissal_ids_defaults_empty(
        self, tmp_path: Path
    ) -> None:
        """Older JSON state remains readable without dismissal metadata."""
        repo = self._repo(tmp_path)
        pr = self._pr()
        repo.save(pr)
        raw = json.loads((tmp_path / "state.json").read_text())
        del raw["reviewed"]["owner/repo/42"]["dismissed_item_ids"]
        (tmp_path / "state.json").write_text(json.dumps(raw))

        loaded = repo.find(pr.id)

        assert loaded is not None

    def test_repairs_legacy_findings_without_ids(self, tmp_path: Path) -> None:
        """Legacy findings with blank IDs are assigned IDs and persisted."""
        repo = self._repo(tmp_path)
        item = self._item(item_id="", severity=ItemSeverity.MINOR)
        pr = self._pr(reviews=(self._review(items=[item]),))
        repo.save(pr)
        state_file = tmp_path / "state.json"
        raw = json.loads(state_file.read_text())
        raw_item = raw["reviewed"]["owner/repo/42"]["reviews"][0]["items"][0]
        raw_item["id"] = ""
        state_file.write_text(json.dumps(raw))

        loaded = repo.find(pr.id)

        assert loaded is not None
        repaired_id = loaded.reviews[0].items[0].id
        assert repaired_id
        persisted = json.loads(state_file.read_text())
        assert (
            persisted["reviewed"]["owner/repo/42"]["reviews"][0]["items"][0]["id"]
            == repaired_id
        )

    def test_claim_comment_repairs_legacy_blank_finding_id(
        self, tmp_path: Path
    ) -> None:
        """Command processing repairs legacy IDs before claiming a comment."""
        repo = self._repo(tmp_path)
        pr = self._pr(
            reviews=(self._review(items=[self._item(item_id="")]),)
        )
        repo.save(pr)
        state_file = tmp_path / "state.json"
        raw = json.loads(state_file.read_text())
        raw["reviewed"]["owner/repo/42"]["reviews"][0]["items"][0]["id"] = ""
        state_file.write_text(json.dumps(raw))

        claimed = repo.claim_comment(pr.id, CommentId("comment-1"))

        assert claimed is not None
        assert claimed.reviews[0].items[0].id
        persisted = json.loads(state_file.read_text())
        assert (
            persisted["reviewed"]["owner/repo/42"]["processed_comment_ids"]
            == ["comment-1"]
        )

    def test_repairs_blank_ids_in_suggestions_and_praise(
        self, tmp_path: Path
    ) -> None:
        """All persisted finding collections receive IDs during migration."""
        repo = self._repo(tmp_path)
        review = CodeReview(
            verdict=ReviewVerdict.APPROVED,
            summary="No issues",
            model_used="code-review",
            reason="test reason",
            items=[],
            suggestions=[self._item(item_id="", severity=ItemSeverity.INFO)],
            praise=[self._item(item_id="", severity=ItemSeverity.INFO)],
        )
        pr = self._pr(reviews=(review,))
        repo.save(pr)

        loaded = repo.find(pr.id)

        assert loaded is not None
        assert loaded.reviews[0].suggestions[0].id
        assert loaded.reviews[0].praise[0].id

