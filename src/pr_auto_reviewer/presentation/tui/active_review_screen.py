from __future__ import annotations

from textual.app import ComposeResult
from textual.widgets import Static

from pr_auto_reviewer.application.dtos.responses.daemon_status_snapshot import (
    DaemonStatusSnapshot,
)
from pr_auto_reviewer.presentation.tui.active_review_display import ActiveReviewDisplay
from pr_auto_reviewer.presentation.tui.navigation import NavigationScroll
from pr_auto_reviewer.presentation.tui.snapshot_detail_screen import (
    SnapshotDetailScreen,
)


class ActiveReviewScreen(SnapshotDetailScreen):
    """Show the current review and refresh its progress live."""

    def compose(self) -> ComposeResult:
        with NavigationScroll(id="active-review-content", mode=self._navigation_mode):
            yield Static("Active review", classes="detail-title")
            yield Static("No active review", id="active-review", classes="detail-panel")
            yield Static("", id="error")

    def _render_snapshot(self, snapshot: DaemonStatusSnapshot) -> None:
        review = snapshot.runtime_status.current_review if snapshot.runtime_status else None
        if review is None:
            self.query_one("#active-review", Static).update("No active review")
            return
        self.query_one("#active-review", Static).update(
            ActiveReviewDisplay().details(review)
        )
