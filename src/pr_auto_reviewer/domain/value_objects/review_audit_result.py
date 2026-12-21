"""Result of auditing prior review items and suggestions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from .review_finding_lifecycle import ReviewFindingLifecycle

if TYPE_CHECKING:
    from ..entities.review_finding import ReviewFinding


@dataclass(frozen=True)
class ReviewAuditResult:
    """Audited item projections and their immutable lifecycle histories."""

    items: tuple[ReviewFinding, ...] = ()
    suggestions: tuple[ReviewFinding, ...] = ()
    lifecycles: tuple[ReviewFindingLifecycle, ...] = ()
    audit_sha: str = ""

    def __post_init__(self) -> None:
        """Normalize result collections to immutable tuples."""
        object.__setattr__(self, "items", tuple(self.items))
        object.__setattr__(self, "suggestions", tuple(self.suggestions))
        object.__setattr__(self, "lifecycles", tuple(self.lifecycles))
