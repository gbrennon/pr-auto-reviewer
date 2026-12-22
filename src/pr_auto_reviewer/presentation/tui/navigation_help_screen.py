from __future__ import annotations

from typing import ClassVar

from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import ModalScreen
from textual.widgets import Footer, Header, Static

from pr_auto_reviewer.presentation.tui.navigation import (
    NavigationContainer,
    NavigationOrientation,
)
from pr_auto_reviewer.presentation.tui.navigation_controller import NavigationController


class NavigationHelpScreen(ModalScreen[None]):
    """Show active navigation instructions without leaving the current screen."""

    CSS = """
    NavigationHelpScreen {
        align: center middle;
        background: $background 80%;
    }
    #navigation-help-dialog {
        width: 72;
        max-width: 90%;
        height: auto;
        max-height: 80%;
        padding: 1 2;
        border: round $accent;
        background: $panel;
    }
    #help-title {
        text-style: bold;
        margin-bottom: 1;
    }
    #help-bindings {
        height: auto;
    }
    """
    BINDINGS: ClassVar[list[Binding]] = []

    def __init__(self, controller: NavigationController) -> None:
        super().__init__()
        self._controller = controller

    def compose(self) -> ComposeResult:
        with NavigationContainer(
            id="navigation-help-dialog",
            orientation=NavigationOrientation.VERTICAL,
        ):
            yield Header()
            yield Static(
                f"{self._controller.mode.value.title()} navigation",
                id="help-title",
            )
            yield Static(
                "\n".join(
                    f"{key}: {action}"
                    for key, action in self._controller.bindings()
                ),
                id="help-bindings",
            )
            yield Static(
                f"Press {self._controller.back_key()} to dismiss",
                id="help-dismiss",
            )
            yield Footer()

    def on_key(self, event) -> None:
        """Dismiss the modal with the active mode's back key."""
        if event.key == self._controller.back_key():
            event.stop()
            event.prevent_default()
            self.dismiss()
