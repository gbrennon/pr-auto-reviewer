from __future__ import annotations

from typing import cast

from textual.events import Key
from textual.screen import Screen

from .event_handler import NavigationEventHandler
from .mode import NavigationMode
from .orientation import NavigationOrientation

class NavigationScreen(Screen[None]):
    """Screen base that updates every navigation-aware control as a group."""

    def __init__(
        self,
        navigation_mode: NavigationMode = NavigationMode.ARROWS,
        orientation: NavigationOrientation = NavigationOrientation.VERTICAL,
    ) -> None:
        super().__init__()
        self._navigation_mode = navigation_mode
        self.orientation = orientation

    def set_navigation_mode(self, mode: NavigationMode) -> None:
        """Apply a navigation mode to this screen and its child controls."""
        from .button import NavigationButton
        from .input import NavigationInput
        from .select import NavigationSelect

        self._navigation_mode = mode
        for widget in self.query("*"):
            if isinstance(
                widget, (NavigationInput, NavigationSelect, NavigationButton)
            ):
                widget.set_navigation_mode(mode)

    def handle_global_key(self, event: Key) -> bool:
        """Forward a global key to the owning application."""
        handler = cast(NavigationEventHandler, self.app)
        return handler.on_key(event)
