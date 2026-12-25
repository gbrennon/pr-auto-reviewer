from __future__ import annotations

from typing import ClassVar

from textual.app import ComposeResult
from textual.binding import BindingType
from textual.widgets import Input, Select, Static

from pr_auto_reviewer.presentation.tui.key_hint_bar import KeyHintBar
from pr_auto_reviewer.presentation.tui.navigation import (
    NavigationInput,
    NavigationMode,
    NavigationScreen,
    NavigationSelect,
)
from pr_auto_reviewer.presentation.tui.repository_credential_port import (
    RepositoryCredentialPort,
)


class RepositoryCredentialsScreen(NavigationScreen):
    """Set or clear optional full-repository role credentials."""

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
        self,
        settings: RepositoryCredentialPort,
        navigation_mode: NavigationMode,
    ) -> None:
        super().__init__(navigation_mode)
        self._settings = settings

    def compose(self) -> ComposeResult:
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
            placeholder="owner/repository", id="repository", mode=self._navigation_mode
        )
        yield Static("Manager token (optional)", classes="field-label")
        yield NavigationInput(
            password=True, id="manager-token", mode=self._navigation_mode
        )
        yield Static("Reviewer token (optional)", classes="field-label")
        yield NavigationInput(
            password=True, id="reviewer-token", mode=self._navigation_mode
        )
        yield Static("", id="status")
        yield Static("", id="error")
        yield KeyHintBar(
            self._navigation_mode, (("ctrl+s", "Save"), ("escape", "Back"))
        )

    def action_back(self) -> None:
        """Return to the settings home."""
        self.app.pop_screen()

    def action_save(self) -> None:
        """Save the repository credentials."""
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
