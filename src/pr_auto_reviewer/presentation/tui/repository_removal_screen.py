from __future__ import annotations

from collections.abc import Callable
from typing import ClassVar

from textual.app import ComposeResult
from textual.binding import Binding
from textual.widgets import Select, Static

from pr_auto_reviewer.presentation.tui.key_hint_bar import KeyHintBar
from pr_auto_reviewer.presentation.tui.navigation import (
    NavigationMode,
    NavigationScreen,
    NavigationSelect,
)
from pr_auto_reviewer.presentation.tui.repository_management_port import (
    RepositoryManagementPort,
)


class RepositoryRemovalScreen(NavigationScreen):
    """Select a registered repository before removing it."""

    CSS = """
    Screen { layout: vertical; overflow-y: auto; }
    .field-label { margin: 1 1 0 1; }
    Select { margin: 0 1; }
    #help, #status, #error { margin: 1; }
    #error { color: $error; }
    """
    BINDINGS: ClassVar[list[Binding]] = [
        Binding("ctrl+x", "remove", "Remove", priority=True),
        Binding("escape", "back", "Back", priority=True),
    ]

    def __init__(
        self,
        settings: RepositoryManagementPort,
        navigation_mode: NavigationMode = NavigationMode.ARROWS,
    ) -> None:
        super().__init__(navigation_mode)
        self._settings = settings

    def compose(self) -> ComposeResult:
        yield Static("Remove repository", id="title")
        yield Static(
            "Select a registered repository to remove it from the allow list.",
            id="help",
        )
        yield Static("Repository", classes="field-label")
        yield NavigationSelect([], id="repository")
        yield Static("", id="status")
        yield Static("", id="error")
        yield KeyHintBar(
            self._navigation_mode, (("ctrl+x", "Remove"), ("escape", "Back"))
        )

    def on_mount(self) -> None:
        """Load registered repositories into the selector."""
        self._render_repositories()

    def action_back(self) -> None:
        """Return to repository management."""
        self.app.pop_screen()

    def navigation_action_for_key(self, key: str) -> Callable[[], None] | None:
        """Return repository removal actions for keys handled by inputs."""
        return self.action_remove if key == "ctrl+x" else None

    def action_remove(self) -> None:
        """Remove the selected repository."""
        try:
            repository = self._selected_repository()
            self._settings.remove_repository(repository)
            self._render_repositories()
            self.query_one("#status", Static).update(f"Removed {repository}")
            self.query_one("#error", Static).update("")
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            self.query_one("#error", Static).update(f"Repository error: {error}")

    def _selected_repository(self) -> str:
        value = self.query_one("#repository", Select).value
        if value is Select.BLANK or not value:
            raise ValueError("select a repository")
        return str(value)

    def _render_repositories(self) -> None:
        repositories = [
            status.repository for status in self._settings.list_repositories()
        ]
        selector = self.query_one("#repository", Select)
        selector.set_options([(repository, repository) for repository in repositories])
        if repositories:
            selector.value = repositories[0]
        else:
            selector.value = Select.BLANK
            self.query_one("#status", Static).update("No repositories registered")
