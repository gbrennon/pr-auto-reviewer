"""Immutable arguments for writing one conversation transcript."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class TranscriptRecord:
    """Transcript payload plus platform-neutral conversation identity."""

    phase_name: str
    repo_path: Path | None
    messages: list[Any]
    metadata: dict[str, Any]
    review_session: str
