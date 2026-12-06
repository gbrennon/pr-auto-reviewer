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
        raw = value.strip().lower()
        if not raw:
            return None
        if raw in (
            "approved",
            "approve",
            "positive",
            "pass",
            "good",
            "clean",
            "acceptable",
            "looks clean",
            "noissues",
            "no issues",
            "no issues found",
            "no_issues",
            "no critical",
            "no critical concerns",
            "no_critical",
            "nothing wrong",
        ):
            return cls.APPROVED
        if raw in (
            "changes_requested",
            "changes requested",
            "request changes",
            "critical",
            "critical problems",
            "changes",
            "request",
            "fail",
            "issues",
            "problems",
            "errors",
            "must",
            "needs",
            "needs work",
            "needs improvement",
            "concerns",
            "blocker",
            "blocking",
            "blocked",
        ):
            return cls.CHANGES_REQUESTED
        if raw == "commented":
            return cls.COMMENTED
        return None
