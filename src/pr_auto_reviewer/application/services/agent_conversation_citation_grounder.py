"""Ground suggestion and praise citations against repository evidence."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pr_auto_reviewer.application.dtos.agent_conversation_citation_context import (
    CitationContext,
)
from pr_auto_reviewer.application.services.agent_conversation_citation_path_finder import (
    CitationPathFinder,
)
from pr_auto_reviewer.domain.ports.logger_port import LoggerPort
from pr_auto_reviewer.domain.services.suggestion_scope_policy import (
    SuggestionScopePolicy,
)


class CitationGrounder:
    """Apply safe path normalization and domain scope policy to metadata."""

    def __init__(
        self,
        logger: LoggerPort,
        path_finder: CitationPathFinder | None = None,
    ) -> None:
        self._logger = logger
        self._path_finder = path_finder or CitationPathFinder()

    def ground(
        self,
        entries: list[dict[str, Any]],
        kind: str,
        repo_path: Path,
        changed_files: list[str],
    ) -> list[dict[str, Any]]:
        """Return entries whose cited paths have sufficient evidence."""
        context = CitationContext(kind, repo_path, changed_files)
        grounded: list[dict[str, Any]] = []
        for entry in entries:
            result = self._ground_entry(entry, context)
            if result is not None:
                grounded.append(result)
        return grounded

    def find_mentioned_file(self, text: str, changed_files: list[str]) -> str:
        """Return the changed file whose name appears in text, if any."""
        return self._path_finder.find(text, changed_files)

    def normalize_path(
        self,
        cited: str,
        repo_path: Path,
        changed_files: list[str] | None = None,
    ) -> str | None:
        """Return a safe repository-relative path when evidence supports it."""
        root = repo_path.resolve()
        candidate = Path(cited)
        was_absolute = candidate.is_absolute()
        if was_absolute:
            try:
                candidate = candidate.resolve().relative_to(root)
            except ValueError:
                return None
        normalized = (
            candidate.as_posix().removeprefix("a/").removeprefix("b/")
        )
        if self.exists_in_repo(normalized, repo_path):
            return normalized
        if was_absolute:
            return None
        changed_paths = [
            Path(path.removeprefix("a/").removeprefix("b/")).as_posix()
            for path in changed_files or []
        ]
        return self._path_finder.find(normalized, changed_paths) or None

    def exists_in_repo(self, cited: str, repo_path: Path) -> bool:
        """Return whether a relative citation resolves inside the repository."""
        root = repo_path.resolve()
        target = (root / cited).resolve()
        return target.is_relative_to(root) and target.exists()

    def _ground_entry(
        self,
        entry: dict[str, Any],
        context: CitationContext,
    ) -> dict[str, Any] | None:
        """Ground one metadata entry according to its collection kind."""
        cited = str(entry.get("file", "")).strip()
        if not cited:
            return entry
        if context.kind == "suggestion":
            return self._ground_suggestion(entry, cited, context)
        return self._ground_other(entry, cited, context)

    def _ground_suggestion(
        self,
        entry: dict[str, Any],
        cited: str,
        context: CitationContext,
    ) -> dict[str, Any] | None:
        """Ground one suggestion citation and apply scope policy."""
        normalized = self.normalize_path(
            cited, context.repo_path, context.changed_files,
        )
        description = str(entry.get("description", ""))
        if SuggestionScopePolicy.keep(
            cited, description, context.changed_files, normalized,
        ):
            entry["file"] = normalized or ""
            return entry
        self._logger.info(
            f"Dropping suggestion citation without scope evidence: {cited}"
        )
        return None

    def _ground_other(
        self,
        entry: dict[str, Any],
        cited: str,
        context: CitationContext,
    ) -> dict[str, Any] | None:
        """Ground praise or non-suggestion metadata citations."""
        if (
            cited in context.changed_files
            or self.exists_in_repo(cited, context.repo_path)
        ):
            return entry
        self._logger.info(
            f"Dropping {context.kind} citation of nonexistent path: {cited}"
        )
        if context.kind == "praise":
            return None
        entry["file"] = ""
        return entry
