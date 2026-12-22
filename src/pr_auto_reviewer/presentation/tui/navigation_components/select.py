from __future__ import annotations

from textual.events import Key
from textual.widgets import Select

from .focus_traversal import NavigationFocusTraversal
from .input import NavigationInput
from .mode import NavigationMode
from .orientation import NavigationOrientation

class NavigationSelect(Select):
    """Select widget that participates in Vim and Emacs focus navigation."""

    def __init__(
        self,
        *args: object,
        mode: NavigationMode = NavigationMode.ARROWS,
        **kwargs: object,
    ) -> None:
        super().__init__(*args, **kwargs)
        self._navigation_mode = mode

    @property
    def navigation_mode(self) -> NavigationMode:
        """Return the active keyboard navigation mode."""
        return self._navigation_mode

    def set_navigation_mode(self, mode: NavigationMode) -> None:
        """Change the keyboard navigation mode."""
        self._navigation_mode = mode

    async def _on_key(self, event: Key) -> None:
        movement = self._movement_for_key(event.key)
        if movement is not None:
            NavigationFocusTraversal.move(self, *movement)
            NavigationInput._consume(event)
            return
        await super()._on_key(event)

    def _movement_for_key(
        self, key: str
    ) -> tuple[NavigationOrientation, bool] | None:
        return NavigationFocusTraversal.movement_for_key(self._navigation_mode, key)
