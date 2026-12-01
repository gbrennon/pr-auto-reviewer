"""ReviewInteractionContext — transcript identity for phase collaboration."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ReviewInteractionContext:
    """Carry review-session metadata across domain-rich phase ports."""

    review_session: str = ""
    pr_identifier_service: str = ""
