from __future__ import annotations

from typing import Protocol


class ServiceLogReaderPort(Protocol):
    """Read recent logs for the running review service."""

    def read(self, limit: int = 200) -> str:
        """Return the newest service log lines."""
        ...
