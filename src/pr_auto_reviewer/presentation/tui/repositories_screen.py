from __future__ import annotations

from collections.abc import Callable
from typing import ClassVar

from textual.app import ComposeResult
from textual.binding import Binding
from textual.widgets import Input, Static

from pr_auto_reviewer.application.dtos.responses.daemon_status_snapshot import (
    DaemonStatusSnapshot,
)
from pr_auto_reviewer.presentation.tui.key_hint_bar import KeyHintBar
from pr_auto_reviewer.presentation.tui.navigation import (
    NavigationContainer,
    NavigationInput,
    NavigationMode,
    NavigationOrientation,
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

    CSS = """
    Screen { layout: vertical; overflow-y: auto; }
    #repository-layout { height: auto; }
    #repository-components { height: auto; width: 1fr; }
    #repository-components > .detail-panel { width: 1fr; }
    """
    BINDINGS: ClassVar[list[Binding]] = [
        Binding("m", "manage", "Manage", priority=True)
    ]

    def __init__(
        self,
        status_provider: Callable[[], DaemonStatusSnapshot],
        settings: SettingsServicesPort | None = None,
        navigation_mode: NavigationMode = NavigationMode.ARROWS,
    ) -> None:
        super().__init__(status_provider, navigation_mode)
        self._settings = settings

    def compose(self) -> ComposeResult:
        with NavigationContainer(
            id="repository-layout", orientation=NavigationOrientation.VERTICAL
        ):
            yield Static("Repositories", classes="detail-title")
            yield NavigationInput(
                placeholder="Filter repositories...",
                id="repository-filter",
                mode=self._navigation_mode,
            )
            with NavigationContainer(
                id="repository-components",
                orientation=NavigationOrientation.HORIZONTAL,
            ):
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
            yield Static("", id="error")
            yield KeyHintBar(
                self._navigation_mode,
                (("m", "Manage repositories"), ("escape", "Back")),
            )

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "repository-filter":
            self._render_snapshot(self._status_provider())

    def navigation_action_for_key(self, key: str) -> Callable[[], None] | None:
        """Return repository management actions for keys handled by inputs."""
        return self.action_manage if key == "m" else None

    def action_manage(self) -> None:
        """Open repository management from the repository overview."""
        if self._settings is not None:
            self.app.push_screen(
                RepositoryManagementScreen(
                    self._settings, self._settings, self._navigation_mode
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
