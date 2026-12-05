from __future__ import annotations

from textual.app import ComposeResult
from textual.widgets import Static

from pr_auto_reviewer.application.dtos.responses.daemon_status_snapshot import (
    DaemonStatusSnapshot,
)
from pr_auto_reviewer.presentation.tui.navigation import NavigationScroll
from pr_auto_reviewer.presentation.tui.snapshot_detail_screen import (
    SnapshotDetailScreen,
)


class CapabilitiesScreen(SnapshotDetailScreen):
    """Show API roles, scopes, and active suspension details."""

    def compose(self) -> ComposeResult:
        with NavigationScroll(id="capabilities-content", mode=self._navigation_mode):
            yield Static("API capabilities", classes="detail-title")
            yield Static(
                "No API capabilities",
                id="capabilities",
                classes="detail-panel",
            )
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
