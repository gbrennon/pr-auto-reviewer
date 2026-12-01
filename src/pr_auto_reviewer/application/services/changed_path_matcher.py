"""Changed-file path matching for suggestion evidence."""

from __future__ import annotations

from pathlib import Path


class ChangedPathMatcher:
    """Match cited paths against normalized changed-file paths."""

    def find(self, cleaned: str, changed_paths: list[str]) -> list[str]:
        """Return changed paths matching an exact, nested, or unique basename cite."""
        matches = []
        for raw_path in changed_paths:
            path = self._normalize(raw_path)
            if self._exact(path, cleaned) or self._nested(path, cleaned):
                matches.append(path)
        return matches

    def _normalize(self, path: str) -> str:
        return Path(path[2:] if path.startswith(("a/", "b/")) else path).as_posix()

    def _exact(self, path: str, cleaned: str) -> bool:
        return path == cleaned

    def _nested(self, path: str, cleaned: str) -> bool:
        return path.endswith("/" + cleaned) or (
            "/" not in cleaned and path.rsplit("/", 1)[-1] == cleaned
        )
