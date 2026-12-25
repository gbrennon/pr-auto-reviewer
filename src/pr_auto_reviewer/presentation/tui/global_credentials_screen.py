from __future__ import annotations

from typing import ClassVar

from textual.app import ComposeResult
from textual.binding import BindingType
from textual.widgets import Input, Select, Static

from pr_auto_reviewer.presentation.tui.global_credential_port import (
    GlobalCredentialPort,
)
from pr_auto_reviewer.presentation.tui.key_hint_bar import KeyHintBar
from pr_auto_reviewer.presentation.tui.navigation import (
    NavigationInput,
    NavigationMode,
    NavigationScreen,
    NavigationSelect,
)


class GlobalCredentialsScreen(NavigationScreen):
    """Set or clear one platform-global role credential."""

    CSS = """
    Screen { layout: vertical; overflow-y: auto; }
    .field-label { margin: 1 1 0 1; }
    Input, Select { margin: 0 1; }
    #help, #status, #error { margin: 1; }
    #error { color: $error; }
    """
    BINDINGS: ClassVar[list[BindingType]] = [
        ("ctrl+s", "save", "Save"),
        ("escape", "back", "Back"),
    ]

    def __init__(
        self, settings: GlobalCredentialPort, navigation_mode: NavigationMode
    ) -> None:
        super().__init__(navigation_mode)
        self._settings = settings

    def compose(self) -> ComposeResult:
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
        yield Static("", id="status")
        yield Static("", id="error")
        yield KeyHintBar(
            self._navigation_mode, (("ctrl+s", "Save"), ("escape", "Back"))
        )

    def action_back(self) -> None:
        """Return to the settings home."""
        self.app.pop_screen()

    def action_save(self) -> None:
        """Save the global credential."""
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
