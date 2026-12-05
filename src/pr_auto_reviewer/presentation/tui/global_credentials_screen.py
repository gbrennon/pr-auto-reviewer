from __future__ import annotations

from typing import ClassVar

from textual.app import ComposeResult
from textual.binding import BindingType
from textual.containers import Horizontal
from textual.widgets import Button, Input, Select, Static

from pr_auto_reviewer.presentation.tui.global_credential_port import (
    GlobalCredentialPort,
)
from pr_auto_reviewer.presentation.tui.navigation import (
    NavigationButton,
    NavigationInput,
    NavigationMode,
    NavigationScreen,
    NavigationScroll,
    NavigationSelect,
)


class GlobalCredentialsScreen(NavigationScreen):
    """Set or clear one platform-global role credential."""

    CSS = """
    Screen { layout: vertical; }
    .field-label { margin: 1 1 0 1; }
    Input, Select, Button { margin: 0 1; }
    #help, #status, #error { margin: 1; }
    #error { color: $error; }
    """
    BINDINGS: ClassVar[list[BindingType]] = []

    def __init__(
        self, settings: GlobalCredentialPort, navigation_mode: NavigationMode
    ) -> None:
        super().__init__(navigation_mode)
        self._settings = settings

    def compose(self) -> ComposeResult:
        with NavigationScroll(id="credentials-content", mode=self._navigation_mode):
            yield Static("Global credentials", id="title")
            yield Static(
                "Global credentials are fallback credentials for one platform and role.",
                id="help",
            )
            yield Static("Platform", classes="field-label")
            yield NavigationSelect(
                [("GitHub", "github"), ("Forgejo", "forgejo")],
                value="github",
                id="platform",
            )
            yield Static("Role", classes="field-label")
            yield NavigationSelect(
                [("Manager", "manager"), ("Reviewer", "reviewer")],
                value="manager",
                id="role",
            )
            yield Static("Token (leave blank to clear this role)", classes="field-label")
            yield NavigationInput(password=True, id="token", mode=self._navigation_mode)
            with Horizontal(classes="screen-actions"):
                yield NavigationButton(
                    "Save global credential",
                    id="save",
                    variant="primary",
                    mode=self._navigation_mode,
                )
                yield NavigationButton("Back", id="back", mode=self._navigation_mode)
            yield Static("", id="status")
            yield Static("", id="error")

    def action_back(self) -> None:
        """Return to the settings home."""
        self.app.pop_screen()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Save or leave the global credential screen."""
        if event.button.id == "back":
            self.action_back()
            return
        try:
            platform = str(self.query_one("#platform", Select).value)
            role = str(self.query_one("#role", Select).value)
            token = self.query_one("#token", Input).value
            self._settings.save_global_credential(platform, role, token)
            action = "cleared" if not token else "saved"
            self.query_one("#status", Static).update(
                f"Global {platform} {role} credential {action}"
            )
            self.query_one("#error", Static).update("")
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            self.query_one("#error", Static).update(f"Credential error: {error}")
