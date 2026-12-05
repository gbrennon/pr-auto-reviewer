from __future__ import annotations

from collections.abc import Callable
from typing import ClassVar

from textual.binding import Binding
from textual.widgets import Static

from pr_auto_reviewer.application.dtos.responses.daemon_status_snapshot import (
    DaemonStatusSnapshot,
)
from pr_auto_reviewer.presentation.tui.navigation import (
    NavigationMode,
    NavigationScreen,
)
from pr_auto_reviewer.presentation.tui.status_error_formatter import (
    StatusErrorFormatter,
)


class SnapshotDetailScreen(NavigationScreen):
    """Base screen that refreshes a daemon snapshot while it is visible."""

    CSS = """
    Screen { layout: vertical; overflow-y: auto; }
    .detail-title { margin: 1; text-style: bold; }
    .detail-panel { border: round $accent; margin: 1; padding: 1; height: auto; }
    #error { color: $error; margin: 1; }
    """
    BINDINGS: ClassVar[list[Binding]] = [
        Binding("q", "back", "Back", priority=True),
        Binding("escape", "back", "Back", priority=True),
    ]

    def __init__(
        self,
        status_provider: Callable[[], DaemonStatusSnapshot],
        navigation_mode: NavigationMode = NavigationMode.ARROWS,
    ) -> None:
        super().__init__()
        self._status_provider = status_provider
        self._navigation_mode = navigation_mode

    def set_navigation_mode(self, mode: NavigationMode) -> None:
        """Keep the active mode when this screen is already open."""
        self._navigation_mode = mode

    def on_mount(self) -> None:
        self.set_interval(1.0, self.refresh_snapshot)
        self.refresh_snapshot()

    def action_back(self) -> None:
        """Return to the dashboard."""
        self.app.pop_screen()

    def refresh_snapshot(self) -> None:
        """Refresh this screen from the application snapshot."""
        try:
            self._render_snapshot(self._status_provider())
            self.query_one("#error", Static).update("")
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            self.query_one("#error", Static).update(
                StatusErrorFormatter().format(str(error))
            )

    def _render_snapshot(self, snapshot: DaemonStatusSnapshot) -> None:
        raise NotImplementedError






