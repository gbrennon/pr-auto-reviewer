"""Tests for ReviewFindingFactory review item validation."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pr_auto_reviewer.domain.services.review_finding_factory import (
    ReviewFindingFactory,
)
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity
from tests.fakes.fake_logger import FakeLogger


class TestBuildReviewFindingsValidation:
    """Tests for ReviewFindingFactory.create concrete-code-evidence rule."""

    def test_real_paths_are_accepted(self, tmp_path: Path) -> None:
        """Items with existing file paths and full code evidence are kept."""
        (tmp_path / "src").mkdir(parents=True)
        (tmp_path / "src" / "real.py").write_text("pass")
        item_dicts: list[dict[str, Any]] = [
            {"file": "src/real.py", "severity": "major", "category": "bug", "description": "bad", "line": "1", "current_code": "pass", "suggested_fix": "return None"}
        ]
        result, _skip_reasons = ReviewFindingFactory(logger=FakeLogger()).create(
            item_dicts, tmp_path,
        )
        assert len(result) == 1
        assert result[0].file_path == "src/real.py"

    def test_deleted_changed_file_is_kept_without_reading_worktree(
        self, tmp_path: Path
    ) -> None:
        """Known deleted files do not crash validation when absent from the clone."""
        item_dicts: list[dict[str, Any]] = [
            {
                "file": "deleted.py",
                "severity": "major",
                "category": "bug",
                "description": "The deleted module still needs review.",
                "line": "1",
                "current_code": "old_value = 1",
                "suggested_fix": "old_value = 2",
            }
        ]

        result, skip_reasons = ReviewFindingFactory(logger=FakeLogger()).create(
            item_dicts, tmp_path, ["deleted.py"],
        )

        assert len(result) == 1
        assert skip_reasons == []
        assert result[0].file_path == "deleted.py"


    def test_hallucinated_paths_are_skipped(self, tmp_path: Path) -> None:
        """Items referencing non-existent files are dropped with warning."""
        item_dicts: list[dict[str, Any]] = [
            {"file": "nonexistent.py", "severity": "critical", "category": "security", "description": "fake", "line": "", "current_code": "", "suggested_fix": ""}
        ]
        result, _skip_reasons = ReviewFindingFactory(logger=FakeLogger()).create(
            item_dicts, tmp_path,
        )
        assert len(result) == 0

    def test_mixed_real_and_hallucinated(self, tmp_path: Path) -> None:
        """Only valid items with full code evidence survive; ids are generated."""
        (tmp_path / "valid.py").write_text("ok")
        item_dicts: list[dict[str, Any]] = [
            {"file": "valid.py", "severity": "minor", "category": "style", "description": "ok", "line": "", "current_code": "ok", "suggested_fix": "fixed"},
            {"file": "fake.py", "severity": "critical", "category": "security", "description": "invented", "line": "", "current_code": "", "suggested_fix": ""},
            {"file": "valid.py", "severity": "major", "category": "bug", "description": "also ok", "line": "", "current_code": "also ok", "suggested_fix": "also fixed"},
        ]
        result, _skip_reasons = ReviewFindingFactory(logger=FakeLogger()).create(
            item_dicts, tmp_path,
        )
        assert len(result) == 2
        assert result[0].id  # ID is generated
        assert result[1].id  # ID is generated

    def test_strips_ab_prefix(self, tmp_path: Path) -> None:
        """File paths with a/ or b/ prefix are normalized before validation."""
        (tmp_path / "src").mkdir(parents=True)
        (tmp_path / "src" / "lib.py").write_text("pass")
        item_dicts: list[dict[str, Any]] = [
            {"file": "a/src/lib.py", "severity": "info", "category": "maintainability", "description": "nice", "line": "", "current_code": "pass", "suggested_fix": "return None"},
        ]
        result, _skip_reasons = ReviewFindingFactory(logger=FakeLogger()).create(
            item_dicts, tmp_path,
        )
        assert len(result) == 1
        assert result[0].file_path == "src/lib.py"

    def test_empty_file_path_with_description_is_kept(self, tmp_path: Path) -> None:
        """Items without a file path but with a real description are preserved."""
        item_dicts: list[dict[str, Any]] = [
            {"file": "", "severity": "major", "category": "architecture", "description": "global concern", "line": "", "current_code": "", "suggested_fix": ""},
        ]
        result, _skip_reasons = ReviewFindingFactory(logger=FakeLogger()).create(
            item_dicts, tmp_path,
        )
        assert len(result) == 1
        assert result[0].file_path == ""

    def test_unresolvable_file_dropped_but_empty_file_kept(
        self, tmp_path: Path
    ) -> None:
        """Findings with a non-existent file are dropped; no-file findings survive."""
        (tmp_path / "src").mkdir(parents=True)
        item_dicts: list[dict[str, Any]] = [
            {
                "file": "src/empty.py",
                "severity": "major",
                "category": "bug",
                "description": "hallucinated finding",
                "line": "",
                "current_code": "",
                "suggested_fix": "",
            },
            {
                "file": "",
                "severity": "info",
                "category": "maintainability",
                "description": "cross-cutting is fine",
                "line": "",
                "current_code": "",
                "suggested_fix": "",
            },
        ]
        result, _skip_reasons = ReviewFindingFactory(logger=FakeLogger()).create(
            item_dicts, tmp_path,
        )
        assert len(result) == 1
        assert result[0].file_path == ""

    def test_item_without_current_code_is_kept(self, tmp_path: Path) -> None:
        """Items with a file path and description but no current_code are preserved."""
        (tmp_path / "src").mkdir(parents=True)
        (tmp_path / "src" / "real.py").write_text("x = 1")
        item_dicts: list[dict[str, Any]] = [
            {
                "file": "src/real.py",
                "severity": "minor",
                "category": "maintainability",
                "description": "Consider renaming variable x",
                "line": "",
                "current_code": "",
                "suggested_fix": "x = renamed_variable",
            },
        ]
        result, _skip_reasons = ReviewFindingFactory(logger=FakeLogger()).create(
            item_dicts, tmp_path,
        )
        assert len(result) == 1
        assert result[0].suggested_fix == "x = renamed_variable"

    def test_item_without_suggested_fix_is_kept(self, tmp_path: Path) -> None:
        """Items with a file path and current_code but no suggested_fix are preserved."""
        (tmp_path / "src").mkdir(parents=True)
        (tmp_path / "src" / "real.py").write_text("x = 1")
        item_dicts: list[dict[str, Any]] = [
            {
                "file": "src/real.py",
                "severity": "minor",
                "category": "maintainability",
                "description": "Consider renaming variable x",
                "line": "",
                "current_code": "x = 1",
                "suggested_fix": "",
            },
        ]
        result, _skip_reasons = ReviewFindingFactory(logger=FakeLogger()).create(
            item_dicts, tmp_path,
        )
        assert len(result) == 1
        assert result[0].current_code == "x = 1"

    def test_item_with_full_code_evidence_is_accepted(self, tmp_path: Path) -> None:
        """Items with file_path, current_code, and suggested_fix are kept."""
        (tmp_path / "src").mkdir(parents=True)
        (tmp_path / "src" / "real.py").write_text("x = 1")
        item_dicts: list[dict[str, Any]] = [
            {
                "file": "src/real.py",
                "severity": "minor",
                "category": "maintainability",
                "description": "Consider renaming variable x",
                "line": "",
                "current_code": "x = 1",
                "suggested_fix": "x = count",
            },
        ]
        result, _skip_reasons = ReviewFindingFactory(logger=FakeLogger()).create(
            item_dicts, tmp_path,
        )
        assert len(result) == 1
        assert result[0].file_path == "src/real.py"
        assert result[0].current_code == "x = 1"
        assert result[0].suggested_fix == "x = count"

    def test_empty_repo_path_keeps_descriptive_items(self, tmp_path: Path) -> None:
        """Without a repo path, findings with non-empty descriptions are preserved."""
        item_dicts: list[dict[str, Any]] = [
            {"file": "src/foo.py", "severity": "major", "category": "bug", "description": "bad", "line": "1", "current_code": "pass", "suggested_fix": "return None"},
            {"file": "src/nonexistent.py", "severity": "critical", "category": "security", "description": "fake", "line": "", "current_code": "", "suggested_fix": ""},
        ]
        result, _skip_reasons = ReviewFindingFactory(logger=FakeLogger()).create(
            item_dicts, None,
        )
        assert len(result) == 2

    def test_crosscutting_finding_without_code_evidence_is_kept(
        self, tmp_path: Path
    ) -> None:
        """Cross-cutting findings without a file_path are preserved when descriptive."""
        item_dicts: list[dict[str, Any]] = [
            {
                "file": "",
                "severity": "major",
                "category": "architecture",
                "description": "No error handling for file not found cases across the codebase",
                "line": "",
                "current_code": "",
                "suggested_fix": "Add centralized file-not-found error handling middleware",
            },
        ]
        result, _skip_reasons = ReviewFindingFactory(logger=FakeLogger()).create(
            item_dicts, tmp_path,
        )
        assert len(result) == 1

    def test_drops_items_with_invalid_line_numbers(self, tmp_path: Path) -> None:
        """Items with invalid line numbers are dropped."""
        (tmp_path / "src").mkdir(parents=True)
        (tmp_path / "src" / "foo.py").write_text("\n".join(["line " + str(i) for i in range(1, 11)]))
        item_dicts: list[dict[str, Any]] = [
            {
                "file": "src/foo.py",
                "severity": "major",
                "category": "bug",
                "description": "valid line",
                "line": "5",
                "current_code": "line 5",
                "suggested_fix": "fixed",
            },
            {
                "file": "src/foo.py",
                "severity": "critical",
                "category": "security",
                "description": "invalid line",
                "line": "999",
                "current_code": "made up",
                "suggested_fix": "fixed",
            },
        ]
        result, _skip_reasons = ReviewFindingFactory(logger=FakeLogger()).create(
            item_dicts, tmp_path,
        )
        assert len(result) == 1
        assert result[0].description == "valid line"

    def test_keeps_item_with_unlocatable_code(self, tmp_path: Path) -> None:
        """A finding whose code snippet isn't in the file is kept, not dropped."""
        (tmp_path / "src").mkdir(parents=True)
        (tmp_path / "src" / "foo.py").write_text("def foo():\n    return 42")
        item_dicts: list[dict[str, Any]] = [
            {
                "file": "src/foo.py",
                "severity": "major",
                "category": "bug",
                "description": "correct code",
                "line": "1",
                "current_code": "def foo():",
                "suggested_fix": "def foo() -> int:",
            },
            {
                "file": "src/foo.py",
                "severity": "critical",
                "category": "security",
                "description": "hallucinated code",
                "line": "1",
                "current_code": "def bar():",
                "suggested_fix": "def bar() -> int:",
            },
        ]
        result, skip_reasons = ReviewFindingFactory(logger=FakeLogger()).create(
            item_dicts, tmp_path,
        )
        # A snippet that anchors in the file counts as located even with a
        # matching line adjustment; an unlocatable snippet no longer drops
        # the item — it is downgraded to info with a user-facing status note.
        assert len(result) == 2
        assert {item.description for item in result} == {
            "correct code",
            "hallucinated code",
        }
        downgraded = next(
            item for item in result
            if item.description == "hallucinated code"
        )
        assert downgraded.severity == ItemSeverity.INFO
        assert "Code anchor could not be verified" in downgraded.status_explanation
        assert skip_reasons == []

    def test_relocates_snippet_to_matching_line(self, tmp_path: Path) -> None:
        """A single-line snippet found at another line corrects the anchor."""
        (tmp_path / "src").mkdir(parents=True)
        (tmp_path / "src" / "foo.py").write_text(
            "def foo():\n    x = 1\n    return 42\n"
        )
        item_dicts: list[dict[str, Any]] = [
            {
                "file": "src/foo.py",
                "severity": "major",
                "category": "bug",
                "description": "returns wrong value",
                "line": "2",
                "current_code": "    x = 1",
                "suggested_fix": "    x = 2",
            },
        ]
        result, _skip_reasons = ReviewFindingFactory(logger=FakeLogger()).create(
            item_dicts, tmp_path,
        )
        assert len(result) == 1
        assert result[0].line == "2"

    def test_multiline_snippet_matching_files_is_kept(
        self, tmp_path: Path
    ) -> None:
        """A multi-line current_code that spans matching file lines is kept."""
        (tmp_path / "src").mkdir(parents=True)
        (tmp_path / "src" / "foo.py").write_text(
            "def foo():\n    a = 1\n    b = 2\n    return a + b\n"
        )
        item_dicts: list[dict[str, Any]] = [
            {
                "file": "src/foo.py",
                "severity": "major",
                "category": "bug",
                "description": "off-by-one in total",
                "line": "2",
                "current_code": "    a = 1\n    b = 2",
                "suggested_fix": "    a = 2\n    b = 2",
            },
        ]
        result, _skip_reasons = ReviewFindingFactory(logger=FakeLogger()).create(
            item_dicts, tmp_path,
        )
        assert len(result) == 1
        assert result[0].line == "2"

    def test_fabricated_error_description_skipped(self, tmp_path: Path) -> None:
        """Findings with error-pattern description and no code evidence are dropped."""
        (tmp_path / "src").mkdir(parents=True)
        (tmp_path / "src" / "real.py").write_text("def foo(): pass")
        item_dicts: list[dict[str, Any]] = [
            {
                "file": "src/real.py",
                "severity": "info",
                "category": "quality",
                "description": "File not found in repository path — unable to verify this module",
                "line": "",
                "current_code": "",
                "suggested_fix": "Confirm the file exists and re-run the review",
            },
        ]
        items, _reasons = ReviewFindingFactory(logger=FakeLogger()).create(
            item_dicts, tmp_path,
        )
        assert len(items) == 0

    def test_error_description_with_code_evidence_not_skipped(
        self, tmp_path: Path
    ) -> None:
        """Legitimate findings mentioning error patterns WITH code are kept."""
        (tmp_path / "src").mkdir(parents=True)
        (tmp_path / "src" / "handler.py").write_text("try: ...\nexcept: pass")
        item_dicts: list[dict[str, Any]] = [
            {
                "file": "src/handler.py",
                "severity": "major",
                "category": "error_handling",
                "description": "Bare except clause — file not found errors are silently swallowed",
                "line": "2",
                "current_code": "except: pass",
                "suggested_fix": "except FileNotFoundError as e: logger.error(e)",
            },
        ]
        items, _reasons = ReviewFindingFactory(logger=FakeLogger()).create(
            item_dicts, tmp_path,
        )
        assert len(items) == 1
        assert items[0].description == "Bare except clause — file not found errors are silently swallowed"
