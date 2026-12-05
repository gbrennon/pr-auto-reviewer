from __future__ import annotations

from collections.abc import Callable

from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widgets import Button, Input, Static

from pr_auto_reviewer.application.dtos.responses.daemon_status_snapshot import (
    DaemonStatusSnapshot,
)
from pr_auto_reviewer.presentation.tui.navigation import (
    NavigationButton,
    NavigationInput,
    NavigationMode,
    NavigationScroll,
)
from pr_auto_reviewer.presentation.tui.repository_management_screen import (
    RepositoryManagementScreen,
)
from pr_auto_reviewer.presentation.tui.settings_services_port import (
    SettingsServicesPort,
)
from pr_auto_reviewer.presentation.tui.snapshot_detail_screen import (
    SnapshotDetailScreen,
)


class RepositoriesScreen(SnapshotDetailScreen):
    """Show allowed repositories and open repository management."""

    def __init__(
        self,
        status_provider: Callable[[], DaemonStatusSnapshot],
        settings: SettingsServicesPort | None = None,
        navigation_mode: NavigationMode = NavigationMode.ARROWS,
    ) -> None:
        super().__init__(status_provider, navigation_mode)
        self._settings = settings

    def compose(self) -> ComposeResult:
        with NavigationScroll(id="repositories-content", mode=self._navigation_mode):
            yield Static("Repositories", classes="detail-title")
            yield NavigationInput(
                placeholder="Filter repositories...",
                id="repository-filter",
                mode=self._navigation_mode,
            )
            yield Static(
                "No allowed repositories",
                id="allowed-repositories",
                classes="detail-panel",
            )
            yield Static(
                "No registered credentials",
                id="registered-repositories",
                classes="detail-panel",
            )
            if self._settings is not None:
                with Horizontal(classes="screen-actions"):
                    yield NavigationButton(
                        "Manage repositories",
                        id="manage-repositories",
                        mode=self._navigation_mode,
                    )
            yield Static("", id="error")
    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "repository-filter":
            self._render_snapshot(self._status_provider())

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Open repository management from the repository overview."""
        if event.button.id == "manage-repositories" and self._settings is not None:
            self.app.push_screen(
                RepositoryManagementScreen(
                    self._settings,
                    self._settings,
                    self._navigation_mode,
                )
            )

    def _render_snapshot(self, snapshot: DaemonStatusSnapshot) -> None:
        query = self.query_one("#repository-filter", Input).value.casefold().strip()
        allowed = tuple(dict.fromkeys(snapshot.allowed_repositories))
        lines = [
            f"• {repository}"
            for repository in allowed
            if not query or query in repository.casefold()
        ]
        allowed_text = (
            f"Allowed repositories ({len(lines)})\n" + "\n".join(lines)
            if lines
            else "No matching repositories"
        )
        self.query_one("#allowed-repositories", Static).update(allowed_text)
        self.query_one("#registered-repositories", Static).update(
            self._registered_text(query)
        )

    def _registered_text(self, query: str) -> str:
        if self._settings is None:
            return "Repository management is available from the CLI"
        statuses = [
            status
            for status in self._settings.list_repositories()
            if not query or query in status.repository.casefold()
        ]
        if not statuses:
            return "No registered credentials"
        rows = ["Registered credentials"]
        rows.extend(
            f"• {status.repository}\n"
            f"  manager: {status.manager_source}\n"
            f"  reviewer: {status.reviewer_source}"
            for status in statuses
        )
        return "\n".join(rows)
