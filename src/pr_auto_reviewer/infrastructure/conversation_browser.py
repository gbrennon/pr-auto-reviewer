from __future__ import annotations

from pathlib import Path

from pr_auto_reviewer.infrastructure.config.app_paths import AppPaths
from pr_auto_reviewer.presentation.tui.conversation_browser_port import (
    ConversationBrowserPort,
    ConversationFile,
    ConversationReview,
)


class FileConversationBrowser(ConversationBrowserPort):
    """Browse markdown conversation transcripts stored on disk."""

    def __init__(self, base_dir: Path | str | None = None) -> None:
        self._base_dir = Path(base_dir) if base_dir is not None else AppPaths.state_dir() / "conversations"

    def reviews(self) -> tuple[ConversationReview, ...]:
        if not self._base_dir.exists():
            return ()
        directories = [path for path in self._base_dir.iterdir() if path.is_dir()]
        return tuple(
            ConversationReview(path.name, path)
            for path in sorted(directories, key=self._modified, reverse=True)
        )

    def sessions(self, review: ConversationReview) -> tuple[str, ...]:
        if not review.path.is_dir():
            return ()
        sessions = [path.name for path in review.path.iterdir() if path.is_dir()]
        return tuple(sorted(sessions, reverse=True))

    def files(
        self, review: ConversationReview, session: str
    ) -> tuple[ConversationFile, ...]:
        session_path = review.path / session
        if not session_path.is_dir():
            return ()
        return tuple(
            ConversationFile(path.name, path)
            for path in sorted(session_path.glob("*.md"))
        )

    def read(self, path: Path) -> str:
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def latest_live_file(self, repository: str, pull_request: int) -> ConversationFile | None:
        identifier = f"{repository.replace('/', '_')}_{pull_request}"
        review = next(
            (item for item in self.reviews() if item.identifier == identifier), None
        )
        if review is None:
            return None
        sessions = self.sessions(review)
        if not sessions:
            return None
        files = self.files(review, sessions[0])
        return files[-1] if files else None

    def _modified(self, path: Path) -> float:
        return path.stat().st_mtime
