"""Outbound clock contract for time-bounded application services."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol


class ClockPort(Protocol):
    """Return current wall-clock time."""

    def now(self) -> float | datetime:
        """Return current wall-clock time as epoch seconds or UTC datetime."""
        ...
