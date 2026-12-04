"""Review item lifecycle states."""

from enum import StrEnum


class ReviewFindingStatus(StrEnum):
    """Lifecycle state of a review item."""

    CREATED = "created"
    OPEN = "open"
    RESOLVED = "resolved"
    DISMISSED = "dismissed"

    @property
    def is_active(self) -> bool:
        """Return whether this status remains actionable."""
        return self in (ReviewFindingStatus.CREATED, ReviewFindingStatus.OPEN)

    @property
    def is_terminal(self) -> bool:
        """Return whether this status cannot be reopened."""
        return self in (ReviewFindingStatus.RESOLVED, ReviewFindingStatus.DISMISSED)
