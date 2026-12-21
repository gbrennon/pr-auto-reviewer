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
            evidence_failure = self._evidence_failure(item, repo_path)
            if evidence_failure:
                self._logger.warning(
                    f"Evidence gate dropped finding {item.id}: {evidence_failure}"
                )
                continue
            if self._is_noop(item):
                self._logger.debug(
                    f"S4 no-op gate: dropping finding {item.id} — "
                    "current_code == suggested_fix"
                )
                continue
            survivors.append(item)
        self._log_dropped(len(items), len(survivors))
        return survivors

    def _evidence_failure(self, item: ReviewFinding, repo_path: Path) -> str:
        """Return a deterministic failure for supplied source evidence."""
        if not item.file_path:
            return ""
        full_path = repo_path / item.file_path
        if not full_path.is_file():
            return f"cited file does not exist: {item.file_path}"
        if item.line and not self._line_exists(item.line, full_path):
            return f"cited line does not exist: {item.file_path}:{item.line}"
        if item.current_code and not self._snippet_matcher.matches(
            item.current_code, full_path
        ):
            return f"current_code is absent from {item.file_path}"
        return ""

    def _line_exists(self, line: str, path: Path) -> bool:
        """Return whether a positive integer line exists in a source file."""
        try:
            line_number = int(line)
        except ValueError:
            return False
        if line_number < 1:
            return False
        try:
            return line_number <= len(path.read_text().splitlines())
        except (OSError, UnicodeDecodeError):
            return False

    def _is_noop(self, item: ReviewFinding) -> bool:
        """Return whether the suggested fix repeats the current code."""
        current = item.current_code.strip()
        return bool(current and current == item.suggested_fix.strip())

    def _log_dropped(self, total: int, survivors: int) -> None:
        """Log the number of mechanically rejected findings."""
        dropped = total - survivors
        if dropped:
            self._logger.info(
                f"Synthetic-finding filter dropped {dropped}/{total} items "
                "before LLM verification"
            )
