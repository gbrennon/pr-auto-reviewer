from __future__ import annotations

from textual.events import Key
from typing import Protocol

class NavigationEventHandler(Protocol):
    """Handle global navigation events for nested screens."""

    def on_key(self, event: Key) -> bool: ...
