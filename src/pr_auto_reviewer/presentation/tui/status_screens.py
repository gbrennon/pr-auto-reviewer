from __future__ import annotations

from collections.abc import Callable
from typing import ClassVar

from textual.app import ComposeResult
from textual.binding import Binding
from textual.widgets import Input, Static

from pr_auto_reviewer.application.dtos.responses.daemon_status_snapshot import (
    DaemonStatusSnapshot,
)
from pr_auto_reviewer.presentation.tui.navigation import (
    NavigationInput,
    NavigationMode,
    NavigationScreen,
)


class SnapshotDetailScreen(NavigationScreen):
    """Base screen that refreshes a daemon snapshot while it is visible."""

    CSS = """
    Screen { layout: vertical; overflow-y: auto; }
    .detail-title { margin: 1; text-style: bold; }
    .detail-panel { border: round $accent; margin: 1; padding: 1; height: auto; }
    #error { color: $error; margin: 1; }
    """
    BINDINGS: ClassVar[list[Binding]] = [
        Binding("q", "back", "Back", priority=True),
        Binding("escape", "back", "Back", priority=True),
    ]

    def __init__(
        self,
        status_provider: Callable[[], DaemonStatusSnapshot],
        navigation_mode: NavigationMode = NavigationMode.ARROWS,
    ) -> None:
        super().__init__()
        self._status_provider = status_provider
        self._navigation_mode = navigation_mode

    def set_navigation_mode(self, mode: NavigationMode) -> None:
        """Keep the active mode when this screen is already open."""
        self._navigation_mode = mode

    def on_mount(self) -> None:
        self.set_interval(1.0, self.refresh_snapshot)
        self.refresh_snapshot()

    def action_back(self) -> None:
        """Return to the dashboard."""
        self.app.pop_screen()

    def refresh_snapshot(self) -> None:
        """Refresh this screen from the application snapshot."""
        try:
            self._render_snapshot(self._status_provider())
            self.query_one("#error", Static).update("")
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            self.query_one("#error", Static).update(f"Error: {error}")

    def _render_snapshot(self, snapshot: DaemonStatusSnapshot) -> None:
        raise NotImplementedError


class ActiveReviewScreen(SnapshotDetailScreen):
    """Show the current review and refresh its progress live."""

    def compose(self) -> ComposeResult:
        yield Static("Active review", classes="detail-title")
        yield Static("No active review", id="active-review", classes="detail-panel")
        yield Static("", id="error")

    def _render_snapshot(self, snapshot: DaemonStatusSnapshot) -> None:
        review = snapshot.runtime_status.current_review if snapshot.runtime_status else None
        if review is None:
            self.query_one("#active-review", Static).update("No active review")
            return
        phase = review.phase_name or "starting"
        phase_progress = (
            f"{review.phase_index}/{review.total_phases}"
            if review.total_phases > 0
            else "starting"
        )
        agent = review.subagent_role or "starting"
        turn_progress = (
            f"{review.current_turn}/{review.max_turns}"
            if review.max_turns > 0
            else "starting"
        )
        latest_action = review.last_tool_call or "unavailable"
        if review.last_tool_args:
            latest_action = f"{latest_action} {review.last_tool_args}"
        details = (
            f"Repository: {review.repository}\n"
            f"Pull request: #{review.pr_number} {review.pr_title}\n"
            f"Head SHA: {review.head_sha}\n"
            f"Started: {review.started_at}\n"
            f"Phase: {phase} ({phase_progress})\n"
            f"Agent: {agent}\n"
            f"Turn: {turn_progress}\n"
            f"Latest action: {latest_action}"
        )
        self.query_one("#active-review", Static).update(details)


class RepositoriesScreen(SnapshotDetailScreen):
    """Show allowed repositories grouped by platform."""

    def compose(self) -> ComposeResult:
        yield Static("Allowed repositories", classes="detail-title")
        yield NavigationInput(placeholder="Filter repositories...", id="repository-filter")
        yield Static("No allowed repositories", id="allowed-repositories", classes="detail-panel")
        yield Static("", id="error")

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "repository-filter":
            self._render_snapshot(self._status_provider())

    def _render_snapshot(self, snapshot: DaemonStatusSnapshot) -> None:
        query = self.query_one("#repository-filter", Input).value.casefold().strip()
        lines = [
            f"• {repository}"
            for repository in dict.fromkeys(snapshot.allowed_repositories)
            if not query or query in repository.casefold()
        ]
        self.query_one("#allowed-repositories", Static).update(
            "\n".join(lines) if lines else "No matching repositories"
        )


class CapabilitiesScreen(SnapshotDetailScreen):
    """Show API roles, scopes, and active suspension details."""

    def compose(self) -> ComposeResult:
        yield Static("API capabilities", classes="detail-title")
        yield Static("No API capabilities", id="capabilities", classes="detail-panel")
        yield Static("", id="error")

    def _render_snapshot(self, snapshot: DaemonStatusSnapshot) -> None:
        if not snapshot.capabilities:
            self.query_one("#capabilities", Static).update("No API capabilities")
            return
        lines = []
        for capability in sorted(
            snapshot.capabilities,
            key=lambda item: (
                item.platform.casefold(),
                item.role.casefold(),
                item.scope.casefold(),
            ),
        ):
            scope = capability.scope or "all scopes"
            line = (
                f"{capability.platform}: {capability.role} "
                f"({scope}) via {capability.source_name}"
            )
            if capability.suspension is not None:
                line += (
                    f"; suspended {capability.suspension.remaining}s "
                    f"({capability.suspension.reason})"
                )
            lines.append(line)
        self.query_one("#capabilities", Static).update("\n".join(lines))
