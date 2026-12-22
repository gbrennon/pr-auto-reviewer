from __future__ import annotations

from textual.widget import Widget
from textual.containers import Container

from .orientation import NavigationOrientation

class NavigationContainer(Container):
    """Container with an explicit orientation for keyboard focus movement."""

    def __init__(
        self,
        *children: Widget,
        orientation: NavigationOrientation = NavigationOrientation.VERTICAL,
        **kwargs: object,
    ) -> None:
        super().__init__(*children, **kwargs)
        self.orientation = orientation
        self.styles.layout = orientation.value
