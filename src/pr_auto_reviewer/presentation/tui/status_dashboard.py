from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import ClassVar

from textual.app import App, ComposeResult
from textual.binding import BindingType
from textual.events import Key
from textual.widget import Widget
from textual.widgets import Header, Label, Static

from pr_auto_reviewer.application.dtos.responses.daemon_status_snapshot import (
    DaemonStatusSnapshot,
)
from pr_auto_reviewer.domain.value_objects.daemon_state import DaemonState
from pr_auto_reviewer.presentation.tui.active_review_display import ActiveReviewDisplay
from pr_auto_reviewer.presentation.tui.active_review_screen import ActiveReviewScreen
from pr_auto_reviewer.presentation.tui.capabilities_screen import CapabilitiesScreen
from pr_auto_reviewer.presentation.tui.conversation_browser_port import (
    ConversationBrowserPort,
)
from pr_auto_reviewer.presentation.tui.key_hint_bar import KeyHintBar
from pr_auto_reviewer.presentation.tui.log_screen import LogScreen
from pr_auto_reviewer.presentation.tui.navigation import (
    NavigationContainer,
    NavigationFocusTraversal,
    NavigationInput,
    NavigationMode,
    NavigationOrientation,
    NavigationScreen,
)
from pr_auto_reviewer.presentation.tui.navigation_controller import NavigationController
from pr_auto_reviewer.presentation.tui.navigation_help_screen import (
    NavigationHelpScreen,
)
from pr_auto_reviewer.presentation.tui.navigation_intent import NavigationIntent
from pr_auto_reviewer.presentation.tui.quit_confirmation_screen import (
    QuitConfirmationScreen,
)
from pr_auto_reviewer.presentation.tui.repositories_screen import RepositoriesScreen
from pr_auto_reviewer.presentation.tui.screen_directory_screen import (
    ScreenDirectoryScreen,
)
from pr_auto_reviewer.presentation.tui.settings_screen import SettingsScreen
from pr_auto_reviewer.presentation.tui.settings_services_port import (
    SettingsServicesPort,
)
from pr_auto_reviewer.presentation.tui.status_error_formatter import (
    StatusErrorFormatter,
)


class StatusDashboard(App[None]):
    """Render live daemon status and dashboard actions."""

    COMMAND_PALETTE_BINDING = "ctrl+shift+p"
    BINDINGS: ClassVar[list[BindingType]] = []
    CSS = """
    Screen { layout: vertical; }
    #main { height: 1fr; overflow-y: auto; }
    .panel { border: round $accent; margin: 1 1 0 1; padding: 0 1 1 1; height: auto; min-height: 3; }
    .panel-title { color: $text-muted; text-style: bold; padding: 0 1; margin: 0 -1 1 -1; background: $accent-darken-2; }
    #state { border: round $primary; color: $success; text-style: bold; }
    #screen-help, #action-status, #last-refresh { min-height: 3; }
    #error { color: $error; }
    """
    _SORT_KEYS = ("platform", "repository", "status")

    def __init__(
        self,
        status_provider: Callable[[], DaemonStatusSnapshot],
        settings: SettingsServicesPort | None = None,
        navigation_mode: NavigationMode = NavigationMode.ARROWS,
        log_provider: Callable[[], str] | None = None,
        navigation_controller: NavigationController | None = None,
        conversation_browser: ConversationBrowserPort | None = None,
    ) -> None:
        super().__init__()
        self._status_provider = status_provider
        self._settings = settings
        self._log_provider = log_provider
        self._conversation_browser = conversation_browser
        self._navigation_controller = navigation_controller or NavigationController(
            navigation_mode
        )
        self._emacs_quit_prefix = False
        self._sort_key = self._SORT_KEYS[0]
        self._snapshot: DaemonStatusSnapshot | None = None
        self._paused = False
        self._navigation_mode = navigation_mode
        self._active_review_display = ActiveReviewDisplay()
        self._error_formatter = StatusErrorFormatter()

    def set_navigation_mode(self, mode: NavigationMode) -> None:
        """Apply the active navigation mode to the dashboard and open screens."""
        self._navigation_mode = mode
        self._navigation_controller = NavigationController(mode)
        for screen in self.screen_stack:
            if isinstance(screen, NavigationScreen):
                screen.set_navigation_mode(mode)

    def on_key(self, event: Key) -> bool:
        """Dispatch global navigation before screen-specific bindings."""
        focused = self.screen.focused
        insert_mode = (
            isinstance(focused, NavigationInput) and focused.is_vim_insert_mode
        )
        if self._navigation_mode is NavigationMode.EMACS and self._emacs_quit_prefix:
            self._emacs_quit_prefix = False
            if event.key == "ctrl+c":
                return self._dispatch_navigation(NavigationIntent.QUIT, event)
        if (
            self._navigation_mode is NavigationMode.EMACS
            and event.key == "ctrl+x"
            and not insert_mode
        ):
            self._emacs_quit_prefix = True
            event.stop()
            event.prevent_default()
            return True
        intent = self._navigation_controller.intent_for(
            event.key, insert_mode=insert_mode
        )
        if intent is not NavigationIntent.NONE:
            return self._dispatch_navigation(intent, event)
        if insert_mode:
            return False
        if (
            len(self.screen_stack) > 1
            and isinstance(self.screen, RepositoriesScreen)
            and event.key == "m"
        ):
            self.screen.action_manage()
            event.stop()
            event.prevent_default()
            return True
        if self._move_focus_for_key(event, focused):
            return True
        if len(self.screen_stack) <= 1 and self._dispatch_dashboard_key(event):
            return True
        if (
            self._navigation_mode is NavigationMode.VIM
            and isinstance(focused, NavigationInput)
            and event.key != "i"
            and len(event.key) == 1
            and event.key.isprintable()
        ):
            event.stop()
            event.prevent_default()
            return True
        return False

    def _move_focus_for_key(self, event: Key, focused: Widget | None) -> bool:
        movement = self._movement_for_key(event.key, focused)
        if movement is None or focused is None:
            return False
        orientation, forward = movement
        moved = NavigationFocusTraversal.move(focused, orientation, forward)
        if not moved and orientation is NavigationOrientation.VERTICAL:
            if forward:
                self.screen.focus_next()
            else:
                self.screen.focus_previous()
        event.stop()
        event.prevent_default()
        return True

    def _movement_for_key(
        self,
        key: str,
        focused: Widget | None,
    ) -> tuple[NavigationOrientation, bool] | None:
        if self._navigation_mode is NavigationMode.VIM:
            if isinstance(focused, NavigationInput) and key in {"h", "l"}:
                return None
            return {
                "h": (NavigationOrientation.HORIZONTAL, False),
                "l": (NavigationOrientation.HORIZONTAL, True),
                "j": (NavigationOrientation.VERTICAL, True),
                "k": (NavigationOrientation.VERTICAL, False),
            }.get(key)
        if self._navigation_mode is NavigationMode.EMACS:
            if isinstance(focused, NavigationInput) and key in {"left", "right"}:
                return None
            return {
                "left": (NavigationOrientation.HORIZONTAL, False),
                "right": (NavigationOrientation.HORIZONTAL, True),
                "up": (NavigationOrientation.VERTICAL, False),
                "down": (NavigationOrientation.VERTICAL, True),
                "ctrl+n": (NavigationOrientation.VERTICAL, True),
                "ctrl+p": (NavigationOrientation.VERTICAL, False),
            }.get(key)
        return None

    def _dispatch_dashboard_key(self, event: Key) -> bool:
        actions: dict[str, Callable[[], None]] = {
            "r": self.action_refresh,
            "p": self.action_toggle_pause,
            "i": self.action_show_review,
            "g": self.action_show_repositories,
            "c": self.action_show_capabilities,
            "l": self.action_show_logs,
            "e": self.action_toggle_settings,
            "n": self.action_show_screen_directory,
            "f1": self.action_command_palette,
            "ctrl+o": self.action_command_palette,
        }
        action = actions.get(event.key)
        if action is None:
            return False
        action()
        event.stop()
        event.prevent_default()
        return True

    def _dispatch_navigation(self, intent: NavigationIntent, event: Key) -> bool:
        if intent is NavigationIntent.BACK:
            if len(self.screen_stack) <= 1:
                return False
            event.stop()
            event.prevent_default()
            self.pop_screen()
            return True
        event.stop()
        event.prevent_default()
        if intent is NavigationIntent.HELP:
            self.push_screen(NavigationHelpScreen(self._navigation_controller))
        elif intent is NavigationIntent.QUIT:
            self.push_screen(
                QuitConfirmationScreen(self._navigation_mode), self._finish_quit
            )
        return True

    def _finish_quit(self, confirmed: bool | None) -> None:
        if confirmed is True:
            self.exit()

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with NavigationContainer(id="main", orientation=NavigationOrientation.VERTICAL):
            with NavigationContainer(
                classes="panel", orientation=NavigationOrientation.VERTICAL
            ):
                yield Label("State", classes="panel-title")
                yield Static("Loading", id="state")
            with NavigationContainer(
                classes="panel", orientation=NavigationOrientation.VERTICAL
            ):
                yield Label("Daemon details", classes="panel-title")
                yield Static(
                    "PID: unavailable\nMode: unavailable\nCycle: unavailable",
                    id="daemon-details",
                )
            with NavigationContainer(
                classes="panel", orientation=NavigationOrientation.VERTICAL
            ):
                yield Label("Active review", classes="panel-title")
                yield Static("No active review", id="active-review-summary")
            with NavigationContainer(
                classes="panel", orientation=NavigationOrientation.VERTICAL
            ):
                yield Label("Refresh status", classes="panel-title")
                yield Static("Live refresh enabled", id="action-status")
            with NavigationContainer(
                classes="panel", orientation=NavigationOrientation.VERTICAL
            ):
                yield Label("Errors", classes="panel-title")
                yield Static("None", id="error")
            with NavigationContainer(
                classes="panel", orientation=NavigationOrientation.VERTICAL
            ):
                yield Label("Refresh time", classes="panel-title")
                yield Static("", id="last-refresh")
        yield KeyHintBar(
            self._navigation_mode,
            (
                ("r", "Refresh"),
                ("p", "Pause"),
                ("i", "Review"),
                ("g", "Repositories"),
                ("c", "Capabilities"),
                ("l", "Logs"),
                ("e", "Settings"),
                ("n", "Screens"),
                ("q", "Quit"),
            ),
        )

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

    def action_show_screen_directory(self) -> None:
        """Open the grouped screen directory."""
        self.push_screen(
            ScreenDirectoryScreen(self._open_screen_entry, self._navigation_mode)
        )

    def _open_screen_entry(self, entry: str) -> None:
        actions = {
            "repositories": self.action_show_repositories,
            "active-review": self.action_show_review,
            "settings": self.action_toggle_settings,
            "logs": self.action_show_logs,
        }
        action = actions.get(entry)
        if action is not None:
            action()

    def action_show_review(self) -> None:
        """Open the live active-review screen."""
        self.push_screen(
            ActiveReviewScreen(
                self._status_provider,
                self._navigation_mode,
                self._conversation_browser,
            )
        )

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
        self.push_screen(
            CapabilitiesScreen(self._status_provider, self._navigation_mode)
        )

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
                    elapsed = int(
                        (datetime.now(started.tzinfo) - started).total_seconds()
                    )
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
        review = (
            snapshot.runtime_status.current_review if snapshot.runtime_status else None
        )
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
