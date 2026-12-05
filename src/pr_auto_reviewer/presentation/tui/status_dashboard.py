from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import ClassVar

from textual.app import App, ComposeResult
from textual.containers import Vertical
from textual.events import Key
from textual.widgets import Footer, Header, Label, Static

from pr_auto_reviewer.application.dtos.responses.daemon_status_snapshot import (
    DaemonStatusSnapshot,
)
from pr_auto_reviewer.domain.value_objects.daemon_state import DaemonState
from pr_auto_reviewer.presentation.tui.active_review_display import ActiveReviewDisplay
from pr_auto_reviewer.presentation.tui.active_review_screen import ActiveReviewScreen
from pr_auto_reviewer.presentation.tui.capabilities_screen import CapabilitiesScreen
from pr_auto_reviewer.presentation.tui.log_screen import LogScreen
from pr_auto_reviewer.presentation.tui.navigation import (
    NavigationInput,
    NavigationMode,
    NavigationScreen,
)
from pr_auto_reviewer.presentation.tui.repositories_screen import RepositoriesScreen
from pr_auto_reviewer.presentation.tui.settings_screen import SettingsScreen
from pr_auto_reviewer.presentation.tui.settings_services_port import (
    SettingsServicesPort,
)
from pr_auto_reviewer.presentation.tui.status_error_formatter import (
    StatusErrorFormatter,
)


class StatusDashboard(App[None]):
    """Render live daemon status and dashboard actions."""

    CSS = """
    Screen { layout: vertical; }
    #main { height: 1fr; overflow-y: auto; }
    .panel { border: round $accent; margin: 1 1 0 1; padding: 0 1 1 1; height: auto; min-height: 3; }
    .panel-title { color: $text-muted; text-style: bold; padding: 0 1; margin: 0 -1 1 -1; background: $accent-darken-2; }
    #state { border: round $primary; color: $success; text-style: bold; }
    #screen-help, #action-status, #last-refresh { min-height: 3; }
    #error { color: $error; }
    """
    COMMAND_PALETTE_BINDING = "ctrl+shift+p"
    BINDINGS: ClassVar[list[tuple[str, str, str]]] = [
        ("q", "quit", "Quit"),
        ("r", "refresh", "Refresh"),
        ("p", "toggle_pause", "Pause"),
        ("i", "show_review", "Active review"),
        ("g", "show_repositories", "Repositories"),
        ("c", "show_capabilities", "Capabilities"),
        ("l", "show_logs", "Logs"),
        ("e", "toggle_settings", "Settings"),
        ("f1", "command_palette", "Commands"),
        ("ctrl+o", "command_palette", "Commands"),
    ]
    _SORT_KEYS = ("platform", "repository", "status")

    def __init__(
        self,
        status_provider: Callable[[], DaemonStatusSnapshot],
        settings: SettingsServicesPort | None = None,
        navigation_mode: NavigationMode = NavigationMode.ARROWS,
        log_provider: Callable[[], str] | None = None,
    ) -> None:
        super().__init__()
        self._status_provider = status_provider
        self._settings = settings
        self._log_provider = log_provider
        self._sort_key = self._SORT_KEYS[0]
        self._snapshot: DaemonStatusSnapshot | None = None
        self._paused = False
        self._navigation_mode = navigation_mode
        self._active_review_display = ActiveReviewDisplay()
        self._error_formatter = StatusErrorFormatter()

    def set_navigation_mode(self, mode: NavigationMode) -> None:
        """Apply the active navigation mode to the dashboard and open screens."""
        self._navigation_mode = mode
        for screen in self.screen_stack:
            if isinstance(screen, NavigationScreen):
                screen.set_navigation_mode(mode)

    def on_key(self, event: Key) -> None:
        """Move focus globally for the configured keyboard navigation mode."""
        focused = self.focused
        if isinstance(focused, NavigationInput) and focused.is_vim_insert_mode:
            return
        if self._navigation_mode is NavigationMode.VIM:
            if event.key == "j":
                self.screen.focus_next()
            elif event.key == "k":
                self.screen.focus_previous()
            else:
                return
        elif self._navigation_mode is NavigationMode.EMACS:
            if event.key == "ctrl+n":
                self.screen.focus_next()
            elif event.key == "ctrl+p":
                self.screen.focus_previous()
            else:
                return
        else:
            return
        event.stop()
        event.prevent_default()

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Vertical(id="main"):
            with Vertical(classes="panel"):
                yield Label("State", classes="panel-title")
                yield Static("Loading", id="state")
            with Vertical(classes="panel"):
                yield Label("Daemon details", classes="panel-title")
                yield Static("PID: unavailable\nMode: unavailable\nCycle: unavailable", id="daemon-details")
            with Vertical(classes="panel"):
                yield Label("Active review", classes="panel-title")
                yield Static("No active review", id="active-review-summary")
            with Vertical(classes="panel"):
                yield Label("Navigation", classes="panel-title")
                yield Static(
                    "i Active review   g Repositories   c Capabilities   l Logs",
                    id="screen-help",
                )
            with Vertical(classes="panel"):
                yield Label("Refresh status", classes="panel-title")
                yield Static("Live refresh enabled", id="action-status")
            with Vertical(classes="panel"):
                yield Label("Errors", classes="panel-title")
                yield Static("None", id="error")
            with Vertical(classes="panel"):
                yield Label("Refresh time", classes="panel-title")
                yield Static("", id="last-refresh")
        yield Footer()

    def on_mount(self) -> None:
        self.set_interval(1.0, self.refresh_status)
        self.refresh_status()


    def action_refresh(self) -> None:
        """Force an immediate status refresh."""
        self.refresh_status(force=True)
        self.query_one("#action-status", Static).update("Refreshed")

    def action_toggle_pause(self) -> None:
        """Toggle automatic status refresh."""
        self._paused = not self._paused
        state = "paused" if self._paused else "live"
        self.query_one("#action-status", Static).update(
            f"Auto-refresh {state} (r to refresh)"
        )

    def action_toggle_settings(self) -> None:
        """Open the dedicated settings screen."""
        if self._settings is None:
            self.query_one("#action-status", Static).update("Settings unavailable")
            return
        self.push_screen(
            SettingsScreen(
                self._settings,
                self._navigation_mode,
                on_navigation_mode_changed=self.set_navigation_mode,
            )
        )

    def action_show_review(self) -> None:
        """Open the live active-review screen."""
        self.push_screen(ActiveReviewScreen(self._status_provider, self._navigation_mode))

    def action_show_repositories(self) -> None:
        """Open the allowed-repositories screen."""
        self.push_screen(
            RepositoriesScreen(
                self._status_provider,
                self._settings,
                self._navigation_mode,
            )
        )

    def action_show_capabilities(self) -> None:
        """Open the API-capabilities screen."""
        self.push_screen(CapabilitiesScreen(self._status_provider, self._navigation_mode))

    def action_show_logs(self) -> None:
        """Open the recent service log screen."""
        if self._log_provider is None:
            self.query_one("#action-status", Static).update("Logs unavailable")
            return
        self.push_screen(LogScreen(self._log_provider, self._navigation_mode))

    def refresh_status(self, force: bool = False) -> None:
        """Refresh dashboard rows from the application snapshot."""
        if self._paused and not force:
            return
        try:
            snapshot = self._status_provider()
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            self._snapshot = None
            self.query_one("#state", Static).update("ERROR")
            self.query_one("#error", Static).update(
                self._error_formatter.format(str(error))
            )
            self._update_refresh_time()
            return
        self._snapshot = snapshot
        self.query_one("#state", Static).update(self._state_text(snapshot))
        self._render_daemon_details(snapshot)
        self._render_active_review(snapshot)
        error = (
            snapshot.runtime_status.last_error
            if snapshot.runtime_status and snapshot.runtime_status.last_error
            else ""
        )
        self.query_one("#error", Static).update(
            self._error_formatter.format(error) if error else "None"
        )
        self._update_refresh_time()

    def _render_daemon_details(self, snapshot: DaemonStatusSnapshot) -> None:
        status = snapshot.runtime_status
        if status is None:
            details = (
                "PID: unavailable\nMode: unavailable\n"
                "Cycle: unavailable\nPoll interval: unavailable"
            )
        else:
            mode = "daemon" if status.daemon_mode else "one-shot"
            alive = "alive" if snapshot.daemon_alive else "not running"
            waiting = ""
            if status.state is DaemonState.IDLE:
                try:
                    started = datetime.fromisoformat(status.updated_at)
                    elapsed = int((datetime.now(started.tzinfo) - started).total_seconds())
                    waiting = f"\nStopwatch: {max(0, elapsed)}s waiting"
                except ValueError:
                    waiting = ""
            details = (
                f"PID: {status.pid} ({alive})\n"
                f"Mode: {mode}\n"
                f"Cycle: {status.current_cycle}\n"
                f"Poll interval: {status.poll_interval_seconds}s\n"
                f"Updated: {status.updated_at}{waiting}"
            )
        self.query_one("#daemon-details", Static).update(details)

    def _render_active_review(self, snapshot: DaemonStatusSnapshot) -> None:
        review = snapshot.runtime_status.current_review if snapshot.runtime_status else None
        if review is None:
            self.query_one("#active-review-summary", Static).update("No active review")
            return
        self.query_one("#active-review-summary", Static).update(
            self._active_review_display.summary(review)
        )


    def _update_refresh_time(self) -> None:
        self.query_one("#last-refresh", Static).update(
            f"Last refresh: {datetime.now().astimezone().isoformat(timespec='seconds')}"
        )

    def _state_text(self, snapshot: DaemonStatusSnapshot) -> str:
        status = snapshot.runtime_status
        if status is None:
            return "STOPPED (no status file found)"
        if not snapshot.daemon_alive:
            return f"STOPPED (PID {status.pid} is not running)"
        if status.state is DaemonState.ERROR or status.last_error:
            return "ERROR / RETRYING"
        if status.state is DaemonState.REVIEWING:
            return "REVIEWING"
        return "IDLE / WAITING"



