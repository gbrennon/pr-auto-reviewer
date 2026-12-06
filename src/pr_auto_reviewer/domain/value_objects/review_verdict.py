"""ReviewVerdict — enumerated conclusion of a code review."""

from enum import StrEnum


class ReviewVerdict(StrEnum):
    """Enumerated conclusion of a code review.

    Maps to platform-specific events (APPROVED, REQUEST_CHANGES, COMMENT)
    as an adapter concern.
    """

    APPROVED = "approved"
    CHANGES_REQUESTED = "changes_requested"
    COMMENTED = "commented"

    @classmethod
    def coerce(cls, value: object) -> ReviewVerdict | None:
        """Map one exact supported verdict value or alias onto the enum."""
        if value is None:
            return None
        if isinstance(value, ReviewVerdict):
            return value
        if not isinstance(value, str):
            return None
        aliases = {
            "approved": cls.APPROVED,
            "approve": cls.APPROVED,
            "changes_requested": cls.CHANGES_REQUESTED,
            "changes requested": cls.CHANGES_REQUESTED,
            "request changes": cls.CHANGES_REQUESTED,
            "commented": cls.COMMENTED,
        }
        return aliases.get(value.strip().lower())
