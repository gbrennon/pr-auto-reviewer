from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import ClassVar

from textual.app import ComposeResult
from textual.binding import Binding
from textual.widgets import Input, RichLog, Select, Static

from pr_auto_reviewer.application.dtos.responses.daemon_status_snapshot import (
    DaemonStatusSnapshot,
)
from pr_auto_reviewer.domain.value_objects.active_review_progress import (
    ActiveReviewProgress,
)
from pr_auto_reviewer.presentation.tui.active_review_display import ActiveReviewDisplay
from pr_auto_reviewer.presentation.tui.conversation_browser_port import (
    ConversationBrowserPort,
    ConversationFile,
    ConversationReview,
)
from pr_auto_reviewer.presentation.tui.key_hint_bar import KeyHintBar
from pr_auto_reviewer.presentation.tui.navigation import (
    NavigationInput,
    NavigationMode,
    NavigationSelect,
)
from pr_auto_reviewer.presentation.tui.snapshot_detail_screen import (
    SnapshotDetailScreen,
)


class ActiveReviewScreen(SnapshotDetailScreen):
    """Search, inspect, and live-follow persisted review conversations."""

    CSS = """
    Screen { layout: vertical; overflow-y: auto; }
    #active-review { margin: 1; }
    #conversation-search { margin: 0 1; }
    NavigationSelect { margin: 0 1; }
    #conversation-view { margin: 1; padding: 1; height: 1fr; min-height: 12; }
    #conversation-path { margin: 0 1; color: $text-muted; }
    """
    BINDINGS: ClassVar[list[Binding]] = [
        Binding("w", "watch_live", "Watch live", priority=True),
        Binding("r", "refresh_browser", "Refresh", priority=True),
        Binding("escape", "back", "Back", priority=True),
    ]

    def __init__(
        self,
        status_provider: Callable[[], DaemonStatusSnapshot],
        navigation_mode: NavigationMode = NavigationMode.ARROWS,
        conversation_browser: ConversationBrowserPort | None = None,
    ) -> None:
        super().__init__(status_provider, navigation_mode)
        self._conversation_browser = conversation_browser
        self._active_review: ActiveReviewProgress | None = None
        self._reviews: tuple[ConversationReview, ...] = ()
        self._selected_review: ConversationReview | None = None
        self._selected_session = ""
        self._selected_file: ConversationFile | None = None
        self._live = False
        self._last_live_content = ""
        self._last_live_path: Path | None = None

    def compose(self) -> ComposeResult:
        yield Static("Review conversations", classes="detail-title")
        yield Static("No active review", id="active-review")
        yield NavigationInput(
            placeholder="Search repository, PR, session, or conversation file...",
            id="conversation-search",
            mode=self._navigation_mode,
        )
        yield NavigationSelect([], id="review-select", mode=self._navigation_mode)
        yield NavigationSelect([], id="session-select", mode=self._navigation_mode)
        yield NavigationSelect([], id="file-select", mode=self._navigation_mode)
        yield Static("No conversation selected", id="conversation-path")
        yield RichLog(id="conversation-view", markup=False, wrap=False)
        yield Static("", id="error")
        yield KeyHintBar(
            self._navigation_mode,
            (("w", "Watch live"), ("r", "Refresh"), ("escape", "Back")),
        )

    def on_mount(self) -> None:
        super().on_mount()
        self._refresh_browser()
        self.set_interval(1.0, self._refresh_live_view)

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "conversation-search":
            self._refresh_browser()

    def on_select_changed(self, event: NavigationSelect.Changed) -> None:
        if event.value is Select.BLANK or str(event.value) == "Select.NULL":
            return
        if event.select.id == "review-select":
            self._select_review(str(event.value))
        elif event.select.id == "session-select":
            self._select_session(str(event.value))
        elif event.select.id == "file-select":
            self._select_file(str(event.value))

    def navigation_action_for_key(self, key: str) -> Callable[[], None] | None:
        """Return review actions that must work while search is focused."""
        if key == "w":
            return self.action_watch_live
        if key == "r":
            return self.action_refresh_browser
        return None

    def action_watch_live(self) -> None:
        """Follow the active review's current conversation file."""
        if self._active_review is None or self._conversation_browser is None:
            return
        self._live = True
        self._refresh_live_view()

    def action_refresh_browser(self) -> None:
        """Refresh transcript directories and the selected content."""
        self._refresh_browser()
        self._refresh_live_view()

    def _render_snapshot(self, snapshot: DaemonStatusSnapshot) -> None:
        review = snapshot.runtime_status.current_review if snapshot.runtime_status else None
        self._active_review = review
        if review is None:
            self.query_one("#active-review", Static).update("No active review")
            return
        self.query_one("#active-review", Static).update(
            ActiveReviewDisplay().details(review)
        )

    def _refresh_browser(self) -> None:
        if self._conversation_browser is None:
            return
        try:
            query = self.query_one("#conversation-search", Input).value.casefold().strip()
            self._reviews = tuple(
                review
                for review in self._conversation_browser.reviews()
                if self._matches_review(review, query)
            )
            selector = self.query_one("#review-select", NavigationSelect)
            selector.set_options([(review.identifier, review.identifier) for review in self._reviews])
            if not self._reviews:
                self._clear_selectors()
                return
            selected = self._selected_review if self._selected_review in self._reviews else self._reviews[0]
            if selected != self._selected_review:
                self._selected_session = ""
                self._selected_file = None
            selector.value = selected.identifier
            self._select_review(selected.identifier)
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            self.query_one("#error", Static).update(str(error))

    def _select_review(self, identifier: str) -> None:
        review = next((item for item in self._reviews if item.identifier == identifier), None)
        if review is None or self._conversation_browser is None:
            return
        self._selected_review = review
        try:
            sessions = self._conversation_browser.sessions(review)
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            self.query_one("#error", Static).update(str(error))
            return
        session_selector = self.query_one("#session-select", NavigationSelect)
        session_selector.set_options([(session, session) for session in sessions])
        if not sessions:
            self._clear_file_selector()
            return
        session = self._selected_session if self._selected_session in sessions else sessions[0]
        session_selector.value = session
        self._select_session(session)

    def _select_session(self, session: str) -> None:
        if self._selected_review is None or self._conversation_browser is None:
            return
        self._selected_session = session
        try:
            files = self._conversation_browser.files(self._selected_review, session)
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            self.query_one("#error", Static).update(str(error))
            return
        selector = self.query_one("#file-select", NavigationSelect)
        selector.set_options([(file.name, str(file.path)) for file in files])
        if not files:
            self._clear_file_selector()
            return
        selected = self._selected_file if self._selected_file in files else files[0]
        selector.value = str(selected.path)
        self._select_file(str(selected.path))

    def _select_file(self, path: str) -> None:
        if self._conversation_browser is None:
            return
        file_path = Path(path)
        self._selected_file = ConversationFile(file_path.name, file_path)
        self._live = False
        self._show_content(file_path, self._conversation_browser.read(file_path))

    def _refresh_live_view(self) -> None:
        if not self._live or self._active_review is None or self._conversation_browser is None:
            return
        file = self._conversation_browser.latest_live_file(
            self._active_review.repository, self._active_review.pr_number
        )
        if file is None:
            return
        content = self._conversation_browser.read(file.path)
        self._selected_file = file
        self._show_content(file.path, content, live=True)

    def _show_content(self, path: Path, content: str, live: bool = False) -> None:
        label = "Watching" if live else "Reading"
        self.query_one("#conversation-path", Static).update(f"{label}: {path}")
        view = self.query_one("#conversation-view", RichLog)
        if live and path != self._last_live_path:
            view.write(f"\n--- {path.name} ---")
            view.write(content or "(empty conversation)")
        elif (
            live
            and path == self._last_live_path
            and self._last_live_content
            and content.startswith(self._last_live_content)
        ):
            appended = content[len(self._last_live_content) :]
            if appended:
                view.write(appended)
        else:
            view.clear()
            view.write(content or "(empty conversation)")
        self._last_live_content = content
        self._last_live_path = path if live else None

    def _matches_review(self, review: ConversationReview, query: str) -> bool:
        if not query or query in review.identifier.casefold():
            return True
        if self._conversation_browser is None:
            return False
        for session in self._conversation_browser.sessions(review):
            if query in session.casefold():
                return True
            if any(
                query in conversation.name.casefold()
                for conversation in self._conversation_browser.files(review, session)
            ):
                return True
        return False

    def _clear_selectors(self) -> None:
        for selector_id in ("review-select", "session-select", "file-select"):
            self.query_one(f"#{selector_id}", NavigationSelect).set_options([])
        self.query_one("#conversation-path", Static).update("No conversation selected")
        self.query_one("#conversation-view", RichLog).clear()

    def _clear_file_selector(self) -> None:
        self._selected_file = None
        self.query_one("#file-select", NavigationSelect).set_options([])
        self.query_one("#conversation-path", Static).update("No conversation files")
        self.query_one("#conversation-view", RichLog).clear()
