"""Immutable coverage evidence for one agent conversation."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CoverageFacts:
    """Immutable evidence about readable and successfully inspected files."""

    readable_changed_files: tuple[str, ...] = ()
    readable_coverage_files: tuple[str, ...] = ()
    read_file_paths: frozenset[str] = frozenset()
    read_file_count: int = 0
