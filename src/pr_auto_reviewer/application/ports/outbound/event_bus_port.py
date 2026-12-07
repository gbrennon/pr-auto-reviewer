"""Event bus port for publishing domain events."""

from collections.abc import Callable
from typing import Any, Protocol

EventHandler = Callable[[Any], None]


class EventBusPort(Protocol):
    """Publish domain events to subscribed handlers."""

    def subscribe(self, event_type: type, handler: EventHandler) -> None:
        """Subscribe a handler to one event type."""
        ...

    def publish(self, event: Any) -> None:
        """Publish an event to all handlers subscribed to its type."""
        ...
