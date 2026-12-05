from __future__ import annotations

from typing import ClassVar

from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import Footer, Header, Static

from pr_auto_reviewer.presentation.tui.navigation import NavigationScroll
from pr_auto_reviewer.presentation.tui.navigation_controller import NavigationController


class NavigationHelpScreen(Screen[None]):
    """Show the active mode's global keyboard bindings."""

    BINDINGS: ClassVar[list[Binding]] = [
        Binding("escape", "back", "Back", priority=True),
    ]

    def __init__(self, controller: NavigationController) -> None:
        super().__init__()
        self._controller = controller

    def compose(self) -> ComposeResult:
        yield Header()
        with NavigationScroll(
            id="help-content",
            mode=self._controller.mode,
        ):
            yield Static(
                f"{self._controller.mode.value.title()} navigation", id="help-title"
            )
            yield Static(
                "\n".join(
                    f"{key}: {action}" for key, action in self._controller.bindings()
                ),
                id="help-bindings",
            )
        yield Footer()

    def action_back(self) -> None:
        """Close help and return to the previous screen."""
        self.app.pop_screen()
