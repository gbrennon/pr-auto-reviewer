from __future__ import annotations

from typing import ClassVar

from textual.app import ComposeResult
from textual.binding import Binding
from textual.events import Key
from textual.screen import ModalScreen
from textual.widgets import Label

from pr_auto_reviewer.presentation.tui.key_hint_bar import KeyHintBar
from pr_auto_reviewer.presentation.tui.navigation import (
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
            yield Label("Quit prar?", id="quit-title")
            yield KeyHintBar(
                self._navigation_mode, (("enter", "Quit"), ("escape", "Cancel"))
            )

    def on_key(self, event: Key) -> None:
        """Resolve the confirmation from keyboard actions."""
        if event.key == "enter":
            self.dismiss(True)

    def action_cancel(self) -> None:
        """Cancel the quit request."""
        self.dismiss(False)
