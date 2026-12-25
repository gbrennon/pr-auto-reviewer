from __future__ import annotations

from collections.abc import Callable
from typing import ClassVar

from textual.app import ComposeResult
from textual.binding import Binding
from textual.widgets import RichLog, Static

from pr_auto_reviewer.presentation.tui.key_hint_bar import KeyHintBar
from pr_auto_reviewer.presentation.tui.navigation import (
    NavigationMode,
    NavigationScreen,
)
from pr_auto_reviewer.presentation.tui.status_error_formatter import (
    StatusErrorFormatter,
)
from pr_auto_reviewer.presentation.tui.theme import TuiTheme


class LogScreen(NavigationScreen):
    """Show recent service logs with keyboard navigation and scrolling."""

    CSS = """
    Screen { layout: vertical; overflow-y: hidden; }
    #logs-title { margin: 1; }
    #logs { margin: 1; padding: 1; height: 1fr; min-height: 8; }
    #error { margin: 1; }
    """
    BINDINGS: ClassVar[list[Binding]] = [
        Binding("r", "refresh_logs", "Refresh", priority=True),
        Binding("escape", "back", "Back", priority=True),
        Binding("j", "scroll_down", "Down", priority=True),
        Binding("down", "scroll_down", "Down", priority=True),
        Binding("ctrl+n", "scroll_down", "Down", priority=True),
        Binding("k", "scroll_up", "Up", priority=True),
        Binding("up", "scroll_up", "Up", priority=True),
        Binding("ctrl+p", "scroll_up", "Up", priority=True),
        Binding("pagedown", "page_down", "Page down", priority=True),
        Binding("pageup", "page_up", "Page up", priority=True),
        Binding("home", "scroll_home", "Top", priority=True),
        Binding("end", "scroll_end", "Bottom", priority=True),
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
        yield Static("Service logs", id="logs-title")
        yield RichLog(id="logs", markup=False, wrap=False)
        yield Static("", id="error")
        yield KeyHintBar(
            self._navigation_mode,
            (("r", "Refresh"), ("escape", "Back"), ("j/k", "Scroll")),
        )

    def on_mount(self) -> None:
        """Apply theme tokens and load the initial log content."""
        self.styles.background = self._theme.screen
        self.query_one("#logs-title", Static).styles.color = self._theme.text
        logs = self.query_one("#logs", RichLog)
        logs.styles.color = self._theme.text
        logs.styles.background = self._theme.panel
        logs.styles.border = ("round", self._theme.border)
        self.query_one("#error", Static).styles.color = self._theme.error
        self._refresh_logs()

    def action_back(self) -> None:
        """Return to the dashboard."""
        self.app.pop_screen()

    def action_refresh_logs(self) -> None:
        """Refresh the visible service logs."""
        self._refresh_logs()

    def action_scroll_down(self) -> None:
        """Scroll the logs down by one line."""
        self.query_one("#logs", RichLog).scroll_relative(y=1)

    def action_scroll_up(self) -> None:
        """Scroll the logs up by one line."""
        self.query_one("#logs", RichLog).scroll_relative(y=-1)

    def action_page_down(self) -> None:
        """Scroll the logs down by one page."""
        self.query_one("#logs", RichLog).scroll_page_down()

    def action_page_up(self) -> None:
        """Scroll the logs up by one page."""
        self.query_one("#logs", RichLog).scroll_page_up()

    def action_scroll_home(self) -> None:
        """Move to the first log line."""
        self.query_one("#logs", RichLog).scroll_home()

    def action_scroll_end(self) -> None:
        """Move to the last log line."""
        self.query_one("#logs", RichLog).scroll_end()

    def _refresh_logs(self) -> None:
        """Read and render the latest service logs."""
        logs_widget = self.query_one("#logs", RichLog)
        try:
            logs = self._log_provider().strip() or "No recent logs"
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            logs_widget.clear()
            logs_widget.write("Logs unavailable")
            self.query_one("#error", Static).update(
                self._error_formatter.format(str(error))
            )
            return
        logs_widget.clear()
        logs_widget.write(logs)
        self.query_one("#error", Static).update("")
