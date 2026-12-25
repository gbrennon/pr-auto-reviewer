from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class ConversationReview:
    """One pull-request review directory."""

    identifier: str
    path: Path


@dataclass(frozen=True)
class ConversationFile:
    """One ordered conversation transcript."""

    name: str
    path: Path


class ConversationBrowserPort(Protocol):
    """Read persisted conversation transcripts and locate live transcripts."""

    def reviews(self) -> tuple[ConversationReview, ...]: ...

    def sessions(self, review: ConversationReview) -> tuple[str, ...]: ...

    def files(
        self, review: ConversationReview, session: str
    ) -> tuple[ConversationFile, ...]: ...

    def read(self, path: Path) -> str: ...

    def latest_live_file(self, repository: str, pull_request: int) -> ConversationFile | None: ...
