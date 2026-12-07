"""Mechanical filtering for synthetic review findings."""

from __future__ import annotations

from pathlib import Path

from pr_auto_reviewer.application.services.snippet_matcher import SnippetMatcher
from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.ports.logger_port import LoggerPort


class SyntheticFindingFilter:
    """Drop no-op fixes and snippets absent from readable cited files."""

    def __init__(self, logger: LoggerPort) -> None:
        self._snippet_matcher = SnippetMatcher()
        self._logger = logger
    def filter(self, items: list[ReviewFinding], repo_path: Path) -> list[ReviewFinding]:
        """Return findings that pass the mechanical synthetic-finding gates."""
        survivors: list[ReviewFinding] = []
        for item in items:
            if self._is_noop(item):
                self._logger.debug(
                    f"S4 no-op gate: dropping finding {item.id} — "
                    "current_code == suggested_fix"
                )
                continue
            if self._snippet_is_absent(item, repo_path):
                self._logger.debug(
                    f"S3 snippet-existence gate: dropping finding {item.id} — "
                    f"file not found at {item.file_path}"
                )
                continue
            if self._snippet_is_unmatched(item, repo_path):
                self._logger.warning(
                    f"S3 snippet matcher could not prove finding {item.id} "
                    f"against {item.file_path}; retaining it for LLM verification"
                )
            survivors.append(item)
        self._log_dropped(len(items), len(survivors))
        return survivors

    def _is_noop(self, item: ReviewFinding) -> bool:
        """Return whether the suggested fix repeats the current code."""
        current = item.current_code.strip()
        return bool(current and current == item.suggested_fix.strip())

    def _snippet_is_absent(self, item: ReviewFinding, repo_path: Path) -> bool:
        """Return whether a cited file is absent from the review checkout."""
        if not item.file_path:
            return False
        return not (repo_path / item.file_path).exists()

    def _snippet_is_unmatched(self, item: ReviewFinding, repo_path: Path) -> bool:
        """Return whether a present file does not mechanically match its snippet."""
        current = item.current_code.strip()
        if not item.file_path or not current:
            return False
        full_path = repo_path / item.file_path
        return full_path.exists() and not self._snippet_matcher.matches(
            current, full_path
        )

    def _log_dropped(self, total: int, survivors: int) -> None:
        """Log the number of mechanically rejected findings."""
        dropped = total - survivors
        if dropped:
            self._logger.info(
                f"Synthetic-finding filter dropped {dropped}/{total} items "
                "before LLM verification"
            )
