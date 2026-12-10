"""Synchronous in-memory event bus adapter."""

from collections.abc import Mapping
from typing import Any

from pr_auto_reviewer.application.ports.outbound.event_bus_port import (
    EventBusPort,
    EventHandler,
)


class InMemoryEventBus(EventBusPort):
    """Publish events synchronously to every registered handler."""

    def __init__(
        self,
        handlers: Mapping[type, tuple[EventHandler, ...]] | None = None,
    ) -> None:
        self._handlers: dict[type, list[EventHandler]] = {
            event_type: list(event_handlers)
            for event_type, event_handlers in (handlers or {}).items()
        }

    def subscribe(self, event_type: type, handler: EventHandler) -> None:
        """Register one handler for an event type."""
        self._handlers.setdefault(event_type, []).append(handler)

    def publish(self, event: Any) -> None:
        """Invoke every handler subscribed to the event's exact type."""
        for handler in self._handlers.get(type(event), []):
            handler(event)
