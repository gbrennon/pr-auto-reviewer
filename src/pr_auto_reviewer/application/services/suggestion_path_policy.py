"""Filesystem-safe suggestion target normalization."""

from __future__ import annotations

from pathlib import Path

from pr_auto_reviewer.domain.value_objects.pull_request_diff import PullRequestDiff

from .changed_path_matcher import ChangedPathMatcher
from .suggestion_path_without_clone import SuggestionPathWithoutClone


class SuggestionPathPolicy:
    """Resolve suggestion paths only inside the review clone or changed files."""

    def __init__(self) -> None:
        self._without_clone = SuggestionPathWithoutClone()
        self._matcher = ChangedPathMatcher()

    def safe_path(self, file_path: str, diff: PullRequestDiff) -> str | None:
        """Return a safe repository-relative suggestion path."""
        repo_path = diff.clone_path
        if repo_path is None:
            return self._without_clone.safe_path(file_path, diff)
        root = repo_path.resolve()
        cited = Path(file_path)
        if cited.is_absolute() and not cited.resolve().is_relative_to(root):
            return None
        candidate = (root / cited).resolve()
        direct = self._existing_path(candidate, root)
        if direct is not None:
            return direct
        return self._changed_path(file_path, diff.changed_paths, root)

    def _existing_path(self, candidate: Path, root: Path) -> str | None:
        if not candidate.is_relative_to(root) or not candidate.exists():
            return None
        return candidate.relative_to(root).as_posix()

    def _changed_path(
        self, file_path: str, changed_paths: list[str], root: Path
    ) -> str | None:
        cleaned = file_path.lstrip("/")
        matches = self._matcher.find(cleaned, changed_paths)
        for path in sorted(matches, key=lambda value: (value != cleaned, len(value))):
            if (root / path).exists():
                return path
        return None
