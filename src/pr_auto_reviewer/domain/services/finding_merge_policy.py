"""Duplicate finding selection and evidence merging."""

from __future__ import annotations

from typing import ClassVar

from ..entities.review_finding import ReviewFinding
from ..value_objects.item_severity import ItemSeverity


class FindingMergePolicy:
    """Select the strongest duplicate and retain available evidence."""

    _SEVERITY_RANKS: ClassVar[dict[ItemSeverity, int]] = {
        ItemSeverity.CRITICAL: 4,
        ItemSeverity.MAJOR: 3,
        ItemSeverity.MINOR: 2,
        ItemSeverity.INFO: 1,
    }

    def merge(self, existing: ReviewFinding, new: ReviewFinding) -> ReviewFinding:
        """Return one duplicate, preferring higher severity and existing ties."""
        existing_rank = self._SEVERITY_RANKS.get(existing.severity, 0)
        new_rank = self._SEVERITY_RANKS.get(new.severity, 0)
        primary = new if new_rank > existing_rank else existing
        secondary = existing if primary is new else new
        return self._build_merged_item(primary, secondary)

    def _build_merged_item(
        self, primary: ReviewFinding, secondary: ReviewFinding
    ) -> ReviewFinding:
        return ReviewFinding(
            severity=primary.severity,
            category=primary.category,
            file_path=primary.file_path,
            description=primary.description,
            line=primary.line or secondary.line,
            id=primary.id or secondary.id,
            current_code=primary.current_code or secondary.current_code,
            suggested_fix=primary.suggested_fix or secondary.suggested_fix,
        )
