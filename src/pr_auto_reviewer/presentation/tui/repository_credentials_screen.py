from __future__ import annotations

from typing import ClassVar

from textual.app import ComposeResult
from textual.binding import BindingType
from textual.containers import Horizontal
from textual.widgets import Button, Input, Select, Static

from pr_auto_reviewer.presentation.tui.navigation import (
    NavigationButton,
    NavigationInput,
    NavigationMode,
    NavigationScreen,
    NavigationScroll,
    NavigationSelect,
)
from pr_auto_reviewer.presentation.tui.repository_credential_port import (
    RepositoryCredentialPort,
)


class RepositoryCredentialsScreen(NavigationScreen):
    """Set or clear optional full-repository role credentials."""

    CSS = """
    Screen { layout: vertical; }
    .field-label { margin: 1 1 0 1; }
    Input, Select, Button { margin: 0 1; }
    #help, #status, #error { margin: 1; }
    #error { color: $error; }
    """
    BINDINGS: ClassVar[list[BindingType]] = []

    def __init__(
        self,
        settings: RepositoryCredentialPort,
        navigation_mode: NavigationMode,
    ) -> None:
        super().__init__(navigation_mode)
        self._settings = settings

    def compose(self) -> ComposeResult:
        with NavigationScroll(id="credentials-content", mode=self._navigation_mode):
            yield Static("Repository credentials", id="title")
            yield Static(
                "Leave either role blank to use that role's global fallback. "
                "Leave both blank to clear repository-specific credentials.",
                id="help",
            )
            yield Static("Platform", classes="field-label")
            yield NavigationSelect(
                [("GitHub", "github"), ("Forgejo", "forgejo")],
                value="github",
                id="platform",
            )
            yield Static("Repository owner/name", classes="field-label")
            yield NavigationInput(
                placeholder="owner/repository",
                id="repository",
                mode=self._navigation_mode,
            )
            yield Static("Manager token (optional)", classes="field-label")
            yield NavigationInput(
                password=True, id="manager-token", mode=self._navigation_mode
            )
            yield Static("Reviewer token (optional)", classes="field-label")
            yield NavigationInput(
                password=True, id="reviewer-token", mode=self._navigation_mode
            )
            with Horizontal(classes="screen-actions"):
                yield NavigationButton(
                    "Save repository credentials",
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
        """Save or leave the repository credential screen."""
        if event.button.id == "back":
            self.action_back()
            return
        try:
            platform = str(self.query_one("#platform", Select).value)
            repository = self.query_one("#repository", Input).value.strip()
            if not repository or "/" not in repository:
                raise ValueError("repository owner/name is required")
            manager = self.query_one("#manager-token", Input).value
            reviewer = self.query_one("#reviewer-token", Input).value
            self._settings.save_repository_credentials(
                f"{platform}:{repository}", manager, reviewer
            )
            action = "cleared" if not manager and not reviewer else "saved"
            self.query_one("#status", Static).update(
                f"Repository credentials {action} for {platform}:{repository}"
            )
            self.query_one("#error", Static).update("")
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            self.query_one("#error", Static).update(f"Credential error: {error}")
