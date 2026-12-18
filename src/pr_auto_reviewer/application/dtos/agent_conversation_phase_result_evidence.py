"""Immutable evidence passed to the phase-result builder."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class PhaseResultEvidence:
    """Conversation evidence required to validate and build a phase result.

    Tool actions contain only bounded names in conversation order.
    """

    repo_path: Path
    changed_files: list[str]
    turn_count: int = 0
    read_file_calls: int = 0
    read_file_paths: tuple[str, ...] = ()
    run_snippet_calls: int = 0
    tool_actions: tuple[str, ...] = ()
    unread_changed_files: tuple[str, ...] = ()
    accumulated_praise: tuple[dict[str, Any], ...] = ()
    accumulated_suggestions: tuple[dict[str, Any], ...] = ()
