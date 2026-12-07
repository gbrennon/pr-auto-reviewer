"""Tests for InMemoryEventBus."""

from pr_auto_reviewer.infrastructure.event_bus.in_memory_event_bus import (
    InMemoryEventBus,
)


class SomeEvent:
    """Test event."""

    def __init__(self, value: str) -> None:
        self.value = value


class _RecordingHandler:
    """Record published events."""

    def __init__(self) -> None:
        self.events: list[SomeEvent] = []

    def __call__(self, event: SomeEvent) -> None:
        self.events.append(event)


def test_publish_delivers_event_to_all_subscribers() -> None:
    bus = InMemoryEventBus()
    first = _RecordingHandler()
    second = _RecordingHandler()
    event = SomeEvent("phase complete")

    bus.subscribe(SomeEvent, first)
    bus.subscribe(SomeEvent, second)
    bus.publish(event)

    assert first.events == [event]
    assert second.events == [event]


def test_publish_ignores_event_without_subscribers() -> None:
    InMemoryEventBus().publish(SomeEvent("unobserved"))
