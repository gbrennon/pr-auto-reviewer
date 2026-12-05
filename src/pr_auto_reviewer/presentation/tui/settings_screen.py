from __future__ import annotations

from collections.abc import Callable
from typing import ClassVar

from textual.app import ComposeResult
from textual.binding import BindingType
from textual.containers import Horizontal
from textual.widgets import Button, Static

from pr_auto_reviewer.presentation.tui.general_settings_screen import (
    GeneralSettingsScreen,
)
from pr_auto_reviewer.presentation.tui.global_credentials_screen import (
    GlobalCredentialsScreen,
)
from pr_auto_reviewer.presentation.tui.navigation import (
    NavigationButton,
    NavigationMode,
    NavigationScreen,
    NavigationScroll,
)
from pr_auto_reviewer.presentation.tui.repository_credentials_screen import (
    RepositoryCredentialsScreen,
)
from pr_auto_reviewer.presentation.tui.settings_services_port import (
    SettingsServicesPort,
)
from pr_auto_reviewer.presentation.tui.theme import TuiTheme


class SettingsScreen(NavigationScreen):
    """Settings home screen with explicit actions and injected presentation tokens."""

    CSS = """
    Screen { layout: vertical; }
    #settings-title { margin: 1; text-style: bold; }
    #settings-help { margin: 0 1; }
    .settings-action { margin: 1 1 0 1; height: 3; }
    #action-status, #error { margin: 1; }
    """
    BINDINGS: ClassVar[list[BindingType]] = []

    def __init__(
        self,
        settings: SettingsServicesPort,
        navigation_mode: NavigationMode,
        on_navigation_mode_changed: Callable[[NavigationMode], None] | None = None,
        theme: TuiTheme | None = None,
    ) -> None:
        super().__init__(navigation_mode)
        self._settings = settings
        self._on_navigation_mode_changed = on_navigation_mode_changed
        self._theme = theme or TuiTheme()

    def compose(self) -> ComposeResult:
        with NavigationScroll(id="settings-content", mode=self._navigation_mode):
            yield Static("Settings", id="settings-title")
            yield Static(
                "Choose an action. Credential values are write-only.",
                id="settings-help",
            )
            with Horizontal(classes="screen-actions"):
                yield NavigationButton(
                    "General settings",
                    id="general-settings",
                    classes="settings-action",
                    mode=self._navigation_mode,
                )
                yield NavigationButton(
                    "Global credentials",
                    id="global-credentials",
                    classes="settings-action",
                    mode=self._navigation_mode,
                )
                yield NavigationButton(
                    "Repository credentials",
                    id="repository-credentials",
                    classes="settings-action",
                    mode=self._navigation_mode,
                )
            yield Static("", id="action-status")
            yield Static("", id="error")
    def on_mount(self) -> None:
        """Apply the shared theme to the settings home screen."""
        self.styles.background = self._theme.screen
        self.query_one("#settings-title", Static).styles.color = self._theme.text
        self.query_one("#settings-help", Static).styles.color = self._theme.text_muted
        self.query_one("#error", Static).styles.color = self._theme.error

    def action_back(self) -> None:
        """Return to the dashboard."""
        self.app.pop_screen()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Open the selected settings subscreen."""
        try:
            if event.button.id == "global-credentials":
                self.app.push_screen(
                    GlobalCredentialsScreen(self._settings, self._navigation_mode)
                )
            elif event.button.id == "repository-credentials":
                self.app.push_screen(
                    RepositoryCredentialsScreen(self._settings, self._navigation_mode)
                )
            elif event.button.id == "general-settings":
                self.app.push_screen(
                    GeneralSettingsScreen(
                        self._settings,
                        self._navigation_mode,
                        self._on_navigation_mode_changed,
                    )
                )
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            self.query_one("#error", Static).update(f"Settings error: {error}")
