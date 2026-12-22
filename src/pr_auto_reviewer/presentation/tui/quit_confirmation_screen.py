from __future__ import annotations

from typing import ClassVar

from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import ModalScreen
from textual.widgets import Button, Label

from pr_auto_reviewer.presentation.tui.button_row import TuiButtonRow
from pr_auto_reviewer.presentation.tui.navigation import (
    NavigationButton,
    NavigationContainer,
    NavigationMode,
    NavigationOrientation,
)


class QuitConfirmationScreen(ModalScreen[bool]):
    """Confirm application exit without relying on terminal input prompts."""

    def __init__(self, navigation_mode: NavigationMode = NavigationMode.ARROWS) -> None:
        super().__init__()
        self._navigation_mode = navigation_mode

    BINDINGS: ClassVar[list[Binding]] = [
        Binding("escape", "cancel", "Cancel", priority=True),
    ]

    def compose(self) -> ComposeResult:
        with NavigationContainer(
            id="quit-dialog", orientation=NavigationOrientation.VERTICAL
        ):
            with TuiButtonRow(id="quit-actions"):
                yield NavigationButton(
                    "Cancel", id="quit-cancel", mode=self._navigation_mode
                )
                yield NavigationButton(
                    "Quit",
                    id="quit-confirm",
                    variant="error",
                    mode=self._navigation_mode,
                )
            yield Label("Quit pr-auto-reviewer?", id="quit-title")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Resolve the confirmation from an explicit button action."""
        self.dismiss(event.button.id == "quit-confirm")

    def action_cancel(self) -> None:
        """Cancel the quit request."""
        self.dismiss(False)
