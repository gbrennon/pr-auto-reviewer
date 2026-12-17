"""Production UTC clock adapter."""

from datetime import UTC, datetime


class UtcClock:
    """Return timezone-aware UTC wall-clock timestamps."""

    def now(self) -> datetime:
        """Return the current UTC time."""
        return datetime.now(UTC)
