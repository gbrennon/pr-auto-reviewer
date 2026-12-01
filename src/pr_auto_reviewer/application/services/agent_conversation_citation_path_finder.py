"""Find changed-file names mentioned in conversation metadata."""

from __future__ import annotations

import re


class CitationPathFinder:
    """Match changed-file basenames and stems as distinct text tokens."""

    def find(self, text: str, changed_files: list[str]) -> str:
        """Return the longest changed file mentioned in text."""
        if not text or not changed_files:
            return ""
        for candidate in sorted(changed_files, key=len, reverse=True):
            if self.find_in_candidate(text, candidate):
                return candidate
        return ""

    def find_in_candidate(self, text: str, candidate: str) -> str:
        """Return the matching name for one changed-file candidate."""
        basename = candidate.rsplit("/", 1)[-1]
        if self.contains(text, basename):
            return basename
        stem = basename.rsplit(".", 1)[0]
        if stem and self.contains(text, stem):
            return stem
        return ""

    def contains(self, text: str, name: str) -> bool:
        """Return whether a name appears as a distinct text token."""
        pattern = rf"(?<![A-Za-z0-9_]){re.escape(name)}(?![A-Za-z0-9_])"
        return re.search(pattern, text) is not None
