from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from textual.app import App, ComposeResult
from textual.widgets import RichLog, Static

from pr_auto_reviewer.application.dtos.responses.daemon_status_snapshot import (
    DaemonStatusSnapshot,
)
from pr_auto_reviewer.domain.value_objects.active_review_progress import (
    ActiveReviewProgress,
)
from pr_auto_reviewer.domain.value_objects.daemon_runtime_status import (
    DaemonRuntimeStatus,
)
from pr_auto_reviewer.domain.value_objects.daemon_state import DaemonState
from pr_auto_reviewer.presentation.tui.active_review_screen import ActiveReviewScreen
from pr_auto_reviewer.presentation.tui.conversation_browser_port import (
    ConversationFile,
    ConversationReview,
)
from pr_auto_reviewer.presentation.tui.navigation import NavigationMode


class FakeConversationBrowser:
    def __init__(self) -> None:
        self.review = ConversationReview("owner_repo_42", Path("/transcripts/owner_repo_42"))
        self.first = ConversationFile("01-reviewer.md", self.review.path / "session-a" / "01-reviewer.md")
        self.second = ConversationFile("02-verifier.md", self.review.path / "session-a" / "02-verifier.md")
        self.contents = {self.first.path: "review line", self.second.path: "verifier line"}
        self.live_file = self.first

    def reviews(self) -> tuple[ConversationReview, ...]:
        return (self.review,)

    def sessions(self, review: ConversationReview) -> tuple[str, ...]:
        return ("session-a",)

    def files(self, review: ConversationReview, session: str) -> tuple[ConversationFile, ...]:
        return (self.first, self.second)

    def read(self, path: Path) -> str:
        return self.contents[path]

    def latest_live_file(self, review: ConversationReview) -> ConversationFile:
        return self.live_file


class MissingDirectoryConversationBrowser(FakeConversationBrowser):
    def sessions(self, review: ConversationReview) -> tuple[str, ...]:
        raise FileNotFoundError(review.path)


class ReviewApp(App[None]):
    def __init__(self, screen: ActiveReviewScreen) -> None:
        super().__init__()
        self._screen = screen

    def compose(self) -> ComposeResult:
        yield Static("root", id="root")

    def on_mount(self) -> None:
        self.push_screen(self._screen)


class TestActiveReviewScreen:
    @pytest.fixture
    def snapshot(self) -> DaemonStatusSnapshot:
        review = ActiveReviewProgress("owner/repo", 42, "Title", "abc123", "now")
        runtime = DaemonRuntimeStatus(
            pid=1,
            daemon_mode=True,
            state=DaemonState.REVIEWING,
            updated_at="now",
            poll_interval_seconds=60,
            allowed_repositories=(),
            current_cycle=1,
            current_review=review,
        )
        return DaemonStatusSnapshot(runtime, True, (), ())

    @pytest.mark.asyncio
    async def test_search_matches_conversation_filename(self, snapshot: DaemonStatusSnapshot) -> None:
        browser = FakeConversationBrowser()
        screen = ActiveReviewScreen(lambda: snapshot, NavigationMode.ARROWS, browser)

        async with ReviewApp(screen).run_test() as pilot:
            await pilot.click("#conversation-search")
            await pilot.press("0", "2", "-", "v")
            assert screen.query_one("#review-select").value == "owner_repo_42"
            assert screen._reviews

    @pytest.mark.asyncio
    async def test_refresh_browser_survives_removed_directory(self, snapshot: DaemonStatusSnapshot) -> None:
        browser = MissingDirectoryConversationBrowser()
        screen = ActiveReviewScreen(lambda: snapshot, NavigationMode.ARROWS, browser)

        async with ReviewApp(screen).run_test() as pilot:
            screen.action_refresh_browser()
            await pilot.pause()
            assert "/transcripts/owner_repo_42" in str(screen.query_one("#error").render())

    @pytest.mark.asyncio
    async def test_selecting_file_renders_transcript(self, snapshot: DaemonStatusSnapshot) -> None:
        browser = FakeConversationBrowser()
        screen = ActiveReviewScreen(lambda: snapshot, NavigationMode.ARROWS, browser)

        async with ReviewApp(screen).run_test() as pilot:
            await pilot.pause()
            screen.query_one("#file-select").value = str(browser.second.path)
            await pilot.pause()
            assert "verifier line" in screen.query_one("#conversation-view", RichLog).render_line(0).text
            assert "02-verifier.md" in str(screen.query_one("#conversation-path").render())

    def test_matching_review_without_browser_returns_false(self, snapshot: DaemonStatusSnapshot) -> None:
        screen = ActiveReviewScreen(lambda: snapshot)
        review = ConversationReview("owner_repo_42", Path("/transcripts/owner_repo_42"))

        assert screen._matches_review(review, "session") is False

    @pytest.mark.asyncio
    async def test_live_view_replaces_empty_content_before_appending(self, snapshot: DaemonStatusSnapshot) -> None:
        browser = FakeConversationBrowser()
        screen = ActiveReviewScreen(lambda: snapshot, NavigationMode.ARROWS, browser)

        async with ReviewApp(screen).run_test() as pilot:
            path = browser.first.path
            screen._show_content(path, "", live=True)
            screen._show_content(path, "new content", live=True)
            await pilot.pause()
            log = screen.query_one("#conversation-view", RichLog)
            rendered = "\\n".join(log.render_line(index).text for index in range(10))
            assert "(empty conversation)" not in rendered
            assert "new content" in rendered

    @pytest.mark.asyncio
    @pytest.mark.asyncio
    async def test_watch_live_works_for_selected_review_without_active_runtime_review(
        self, snapshot: DaemonStatusSnapshot
    ) -> None:
        browser = FakeConversationBrowser()
        inactive_snapshot = replace(
            snapshot,
            runtime_status=replace(snapshot.runtime_status, current_review=None),
        )
        screen = ActiveReviewScreen(lambda: inactive_snapshot, NavigationMode.ARROWS, browser)

        async with ReviewApp(screen).run_test() as pilot:
            await pilot.pause()
            screen.action_watch_live()
            await pilot.pause()

            assert screen._live is True
            assert "Watching" in str(screen.query_one("#conversation-path").render())
            assert "review line" in screen.query_one("#conversation-view", RichLog).render_line(0).text

    @pytest.mark.asyncio
    async def test_watch_live_switches_to_new_conversation_file(self, snapshot: DaemonStatusSnapshot) -> None:
        browser = FakeConversationBrowser()
        screen = ActiveReviewScreen(lambda: snapshot, NavigationMode.ARROWS, browser)

        async with ReviewApp(screen).run_test() as pilot:
            screen.action_watch_live()
            browser.live_file = browser.second
            screen._refresh_live_view()
            await pilot.pause()
            log = screen.query_one("#conversation-view", RichLog)
            rendered = "\n".join(log.render_line(index).text for index in range(10))
            assert "review line" in rendered
            assert "verifier line" in rendered
            assert "Watching" in str(screen.query_one("#conversation-path").render())
