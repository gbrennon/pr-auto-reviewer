"""Suggestion target handling when no local clone is available."""

from __future__ import annotations

from pr_auto_reviewer.domain.value_objects.pull_request_diff import PullRequestDiff


class SuggestionPathWithoutClone:
    """Keep only suggestions that directly cite a changed path."""

    def safe_path(self, file_path: str, diff: PullRequestDiff) -> str | None:
        """Return the changed path or no target when evidence is unavailable."""
        if file_path in diff.changed_paths:
            return file_path
        return None
