"""Source-snippet matching used by synthetic-finding filtering."""

from __future__ import annotations

from pathlib import Path


class SnippetMatcher:
    """Match non-empty snippet lines as an ordered subsequence of a file."""

    def matches(self, snippet: str, file_path: Path) -> bool:
        """Return true when every snippet line occurs in source order."""
        try:
            file_text = file_path.read_text()
        except (OSError, UnicodeDecodeError):
            return True
        snippet_lines = self._normalized_lines(snippet)
        if not snippet_lines:
            return True
        file_lines = self._normalized_lines(file_text)
        return self._ordered_match(snippet_lines, file_lines)

    def _normalized_lines(self, text: str) -> list[str]:
        """Normalize code fences and insignificant whitespace for matching."""
        return [
            " ".join(line.split())
            for line in text.splitlines()
            if line.strip() and not line.strip().startswith("```")
        ]

    def _ordered_match(self, snippet_lines: list[str], file_lines: list[str]) -> bool:
        """Check that snippet lines appear in order with optional gaps."""
        position = 0
        for snippet_line in snippet_lines:
            while position < len(file_lines) and file_lines[position] != snippet_line:
                position += 1
            if position == len(file_lines):
                return False
            position += 1
        return True
