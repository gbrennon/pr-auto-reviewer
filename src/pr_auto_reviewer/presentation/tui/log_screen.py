from __future__ import annotations

from collections.abc import Callable
from typing import ClassVar

from textual.app import ComposeResult
from textual.binding import Binding
from textual.widgets import Button, Static

from pr_auto_reviewer.presentation.tui.navigation import NavigationMode, NavigationScreen
from pr_auto_reviewer.presentation.tui.status_error_formatter import StatusErrorFormatter


class LogScreen(NavigationScreen):
    """Show recent service logs with an explicit refresh action."""

    CSS = """
    Screen { layout: vertical; overflow-y: auto; }
    #logs-title { margin: 1; text-style: bold; }
    #logs { border: round $accent; margin: 1; padding: 1; height: auto; min-height: 8; }
    #error { color: $error; margin: 1; }
    """
    BINDINGS: ClassVar[list[Binding]] = [
        Binding("r", "refresh_logs", "Refresh", priority=True),
        Binding("q", "back", "Back", priority=True),
        Binding("escape", "back", "Back", priority=True),
    ]

    def __init__(
        self,
        log_provider: Callable[[], str],
        navigation_mode: NavigationMode = NavigationMode.ARROWS,
    ) -> None:
        super().__init__(navigation_mode)
        self._log_provider = log_provider
        self._error_formatter = StatusErrorFormatter()

    def compose(self) -> ComposeResult:
        yield Static("Service logs", id="logs-title")
        yield Button("Refresh logs", id="refresh-logs")
        yield Static("No logs loaded", id="logs")
        yield Static("", id="error")

    def on_mount(self) -> None:
        self._refresh_logs()

    def action_back(self) -> None:
        """Return to the dashboard."""
        self.app.pop_screen()

    def action_refresh_logs(self) -> None:
        """Refresh the visible service logs."""
        self._refresh_logs()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Refresh logs when the button is selected."""
        if event.button.id == "refresh-logs":
            self._refresh_logs()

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
