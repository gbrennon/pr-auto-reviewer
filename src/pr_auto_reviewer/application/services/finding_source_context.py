"""Source context formatting for finding-verification prompts."""

from __future__ import annotations

from pathlib import Path

from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding

from .snippet_matcher import SnippetMatcher


class FindingSourceContext:
    """Format findings with cited-file context for verifier prompts."""

    def __init__(self) -> None:
        self._snippet_matcher = SnippetMatcher()

    def format_findings(self, items: list[ReviewFinding], repo_path: Path) -> str:
        """Render each finding and any available surrounding source context."""
        parts: list[str] = []
        for index, item in enumerate(items):
            file_content = ""
            if item.file_path:
                full_path = repo_path / item.file_path
                if full_path.exists():
                    file_content = self.extract_file_context(full_path, item.current_code)
            parts.append(
                f"## Finding {index}\n\n"
                f"- **File:** `{item.file_path or '(unknown)'}`\n"
                f"- **Severity:** {item.severity.value}\n"
                f"- **Category:** {item.category.value}\n"
                f"- **Description:** {item.description}\n"
                f"- **Current code:**\n```\n{item.current_code}\n```\n"
                f"- **Suggested fix:**\n```\n{item.suggested_fix}\n```\n"
                f"- **File content (surrounding context):**\n```\n{file_content}\n```\n"
            )
        return "\n\n".join(parts)

    def extract_file_context(self, file_path: Path, snippet: str) -> str:
        """Extract up to 10 preceding and 50 following lines around a snippet."""
        file_text = self._read_file(file_path)
        if file_text is None:
            return "(file could not be read)"
        if not snippet or not snippet.strip():
            return file_text[:2000]
        return self._context_window(file_text, snippet)

    def _read_file(self, file_path: Path) -> str | None:
        """Read source text, treating unreadable files as unavailable."""
        try:
            return file_path.read_text()
        except (OSError, UnicodeDecodeError):
            return None


    def _find_match_line(self, file_lines: list[str], snippet_line: str) -> int | None:
        """Find the first exact or substring match for a snippet line."""
        for index, line in enumerate(file_lines):
            stripped = " ".join(line.split())
            if stripped == snippet_line or snippet_line in stripped:
                return index
        return None

    def _context_window(self, file_text: str, snippet: str) -> str:
        """Return bounded source context around the first snippet line."""
        snippet_lines = self._snippet_matcher.normalized_lines(snippet)
        file_lines = file_text.split("\n")
        match_line = self._find_match_line(file_lines, snippet_lines[0])
        if match_line is None:
            return file_text[:2000]
        window_start = max(0, match_line - 10)
        window_end = min(len(file_lines), match_line + 50)
        return "\n".join(file_lines[window_start:window_end])

