"""UTC clock adapter used by execution-control services."""

from __future__ import annotations

import time


class UtcClock:
    """Return wall-clock seconds suitable for persisted elapsed durations."""

    def now(self) -> float:
        """Return the current UTC epoch timestamp."""
        return time.time()
