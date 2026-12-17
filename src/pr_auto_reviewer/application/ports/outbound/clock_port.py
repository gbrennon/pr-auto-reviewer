"""Outbound clock port for deterministic application timing."""

from datetime import datetime
from typing import Protocol


class ClockPort(Protocol):
    """Provide the current UTC wall-clock time."""

    def now(self) -> datetime:
        """Return the current wall-clock time."""
        ...
