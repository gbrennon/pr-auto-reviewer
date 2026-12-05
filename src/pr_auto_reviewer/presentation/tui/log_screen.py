from __future__ import annotations

from collections.abc import Callable
from typing import ClassVar

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.widgets import Button, Static

from pr_auto_reviewer.presentation.tui.navigation import (
    NavigationButton,
    NavigationMode,
    NavigationScreen,
    NavigationScroll,
)
from pr_auto_reviewer.presentation.tui.status_error_formatter import (
    StatusErrorFormatter,
)
from pr_auto_reviewer.presentation.tui.theme import TuiTheme


class LogScreen(NavigationScreen):
    """Show recent service logs with explicit keyboard actions."""

    CSS = """
    Screen { layout: vertical; }
    #logs-title { margin: 1; text-style: bold; }
    #logs { margin: 1; padding: 1; height: auto; min-height: 8; }
    #error { margin: 1; }
    """
    BINDINGS: ClassVar[list[Binding]] = [
        Binding("r", "refresh_logs", "Refresh", priority=True),
    ]

    def __init__(
        self,
        log_provider: Callable[[], str],
        navigation_mode: NavigationMode = NavigationMode.ARROWS,
        theme: TuiTheme | None = None,
    ) -> None:
        super().__init__(navigation_mode)
        self._log_provider = log_provider
        self._theme = theme or TuiTheme()
        self._error_formatter = StatusErrorFormatter()

    def compose(self) -> ComposeResult:
        with NavigationScroll(id="log-content", mode=self._navigation_mode):
            yield Static("Service logs", id="logs-title")
            with Horizontal(classes="screen-actions"):
                yield NavigationButton(
                    "Refresh logs",
                    id="refresh-logs",
                    mode=self._navigation_mode,
                )
                yield NavigationButton("Back", id="back", mode=self._navigation_mode)
            yield Static("No logs loaded", id="logs")
            yield Static("", id="error")

    def on_mount(self) -> None:
        """Apply theme tokens and load the initial log content."""
        self.styles.background = self._theme.screen
        self.query_one("#logs-title", Static).styles.color = self._theme.text
        self.query_one("#logs", Static).styles.color = self._theme.text
        self.query_one("#logs", Static).styles.background = self._theme.panel
        self.query_one("#logs", Static).styles.border = ("round", self._theme.border)
        self.query_one("#error", Static).styles.color = self._theme.error
        self._refresh_logs()

    def action_back(self) -> None:
        """Return to the dashboard."""
        self.app.pop_screen()

    def action_refresh_logs(self) -> None:
        """Refresh the visible service logs."""
        self._refresh_logs()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Refresh logs or leave when a visible action is selected."""
        if event.button.id == "refresh-logs":
            self._refresh_logs()
        elif event.button.id == "back":
            self.action_back()

    def _refresh_logs(self) -> None:
        """Read and render the latest service logs."""
        try:
            logs = self._log_provider().strip() or "No recent logs"
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            self.query_one("#logs", Static).update("Logs unavailable")
            self.query_one("#error", Static).update(
                self._error_formatter.format(str(error))
            )
            return
        self.query_one("#logs", Static).update(logs)
        self.query_one("#error", Static).update("")
