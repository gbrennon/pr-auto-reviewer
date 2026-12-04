"""FindingDeduplicatorService — merge duplicate review findings."""

from __future__ import annotations

from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.services.finding_identity import FindingIdentity
from pr_auto_reviewer.domain.services.finding_merge_policy import FindingMergePolicy


class FindingDeduplicatorService:
    """Deduplicate review findings while preserving the strongest evidence."""

    def __init__(self) -> None:
        self._identity = FindingIdentity()
        self._merge_policy = FindingMergePolicy()

    def deduplicate(self, items: list[ReviewFinding]) -> list[ReviewFinding]:
        """Return findings with duplicate entries merged in input order."""
        merged: list[ReviewFinding] = []
        for item in items:
            match_index = next(
                (
                    index
                    for index, existing in enumerate(merged)
                    if self._identity.is_duplicate(existing, item)
                ),
                None,
            )
            if match_index is None:
                merged.append(item)
                continue
            merged[match_index] = self._merge_policy.merge(
                merged[match_index], item
            )
        return merged
