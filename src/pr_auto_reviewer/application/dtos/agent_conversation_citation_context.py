"""Immutable context used while grounding conversation metadata."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CitationContext:
    """Repository evidence and metadata collection kind for one pass."""

    kind: str
    repo_path: Path
    changed_files: list[str]
