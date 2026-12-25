from __future__ import annotations

from typing import ClassVar

from textual.app import ComposeResult
from textual.binding import Binding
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
from pr_auto_reviewer.presentation.tui.repository_credentials_screen import (
    RepositoryCredentialsScreen,
)
from pr_auto_reviewer.presentation.tui.repository_management_port import (
    RepositoryManagementPort,
)
from pr_auto_reviewer.presentation.tui.repository_removal_screen import (
    RepositoryRemovalScreen,
)


class RepositoryManagementScreen(NavigationScreen):
    """Register repositories and inspect credential fallback sources."""

    CSS = """
    Screen { layout: vertical; overflow-y: auto; }
    .field-label { margin: 1 1 0 1; }
    Input, Select { margin: 0 1; }
    #repository-list { height: auto; border: round $accent; margin: 1; padding: 1; }
    #status, #error { margin: 1; }
    #error { color: $error; }
    """
    BINDINGS: ClassVar[list[Binding]] = [
        Binding("ctrl+s", "register", "Register", priority=True),
        Binding("ctrl+x", "remove", "Remove", priority=True),
        Binding("e", "edit_credentials", "Edit credentials", priority=True),
        Binding("escape", "back", "Back", priority=True),
    ]

    def __init__(
        self,
        settings: RepositoryManagementPort,
        credential_settings: RepositoryCredentialPort,
        navigation_mode: NavigationMode,
    ) -> None:
        super().__init__(navigation_mode)
        self._settings = settings
        self._credential_settings = credential_settings

    def compose(self) -> ComposeResult:
        yield Static("Repository management", id="title")
        yield Static("Registered repositories", classes="field-label")
        yield Static("", id="repository-list")
        yield Static("Platform", classes="field-label")
        yield NavigationSelect(
            [("GitHub", "github"), ("Forgejo", "forgejo")],
            value="github",
            id="platform",
            mode=self._navigation_mode,
        )
        yield Static("Repository owner/name", classes="field-label")
        yield NavigationInput(
            placeholder="owner/repository", id="repository", mode=self._navigation_mode
        )
        yield Static("", id="status")
        yield Static("", id="error")
        yield KeyHintBar(
            self._navigation_mode,
            (
                ("ctrl+s", "Register"),
                ("ctrl+x", "Remove"),
                ("e", "Edit credentials"),
                ("escape", "Back"),
            ),
        )

    def on_mount(self) -> None:
        """Render registered repositories without credential values."""
        self._render_repositories()

    def action_back(self) -> None:
        """Return to the settings home."""
        self.app.pop_screen()

    def action_register(self) -> None:
        """Register the entered repository."""
        self._register_repository()

    def action_remove(self) -> None:
        """Open repository removal."""
        self.app.push_screen(
            RepositoryRemovalScreen(self._settings, self._navigation_mode)
        )

    def action_edit_credentials(self) -> None:
        """Open repository credential editing."""
        self.app.push_screen(
            RepositoryCredentialsScreen(
                self._credential_settings, self._navigation_mode
            )
        )

    def _register_repository(self) -> None:
        """Persist the entered repository."""
        try:
            repository = self._repository()
            self._settings.add_repository(repository)
            self._render_repositories()
            self.query_one("#status", Static).update(f"Registered {repository}")
            self.query_one("#error", Static).update("")
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            self.query_one("#error", Static).update(f"Repository error: {error}")

    def _repository(self) -> str:
        platform = str(self.query_one("#platform", Select).value)
        repository = self.query_one("#repository", Input).value.strip()
        if not repository or "/" not in repository:
            raise ValueError("repository owner/name is required")
        return f"{platform}:{repository}"

    def _render_repositories(self) -> None:
        rows = []
        for status in self._settings.list_repositories():
            manager = self._credential_line(
                "manager", status.manager_source, status.manager_error
            )
            reviewer = self._credential_line(
                "reviewer", status.reviewer_source, status.reviewer_error
            )
            rows.append(f"{status.repository}\n{manager}\n{reviewer}")
        self.query_one("#repository-list", Static).update(
            "\n\n".join(rows) if rows else "No repositories registered"
        )

    def _credential_line(self, role: str, source: str, error: str) -> str:
        if source != "error":
            return f"  {role}: {source}"
        detail = error or "credential status could not be loaded"
        return f"  {role}: error — {detail}"
