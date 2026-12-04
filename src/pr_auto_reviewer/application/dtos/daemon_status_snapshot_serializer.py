from __future__ import annotations

from dataclasses import asdict
from enum import Enum
from typing import cast

from pr_auto_reviewer.application.dtos.primitive_json import JsonObject, JsonValue
from pr_auto_reviewer.application.dtos.responses.daemon_status_snapshot import (
    DaemonStatusSnapshot,
)


class DaemonStatusSnapshotSerializer:
    """Serialize daemon status values into primitive JSON-shaped data."""

    def serialize(self, snapshot: DaemonStatusSnapshot) -> JsonObject:
        """Return a lossless primitive representation of a status snapshot."""
        return cast(JsonObject, self._normalize(asdict(snapshot)))

    def _normalize(self, value: object) -> JsonValue:
        if isinstance(value, Enum):
            return self._normalize(value.value)
        if isinstance(value, dict):
            return self._mapping(value)
        if isinstance(value, list | tuple):
            return self._sequence(value)
        if type(value) not in (type(None), str, int, float, bool):
            raise TypeError(f"Unsupported snapshot value: {type(value).__name__}")
        return cast(JsonValue, value)

    def _mapping(self, value: dict[object, object]) -> JsonObject:
        return {str(key): self._normalize(item) for key, item in value.items()}

    def _sequence(self, value: list[object] | tuple[object, ...]) -> list[JsonValue]:
        return [self._normalize(item) for item in value]
