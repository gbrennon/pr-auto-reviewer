"""Materialize fail-closed verifier survivor projections."""

from __future__ import annotations

from dataclasses import replace

from pr_auto_reviewer.domain.entities.review_item import ReviewItem
from pr_auto_reviewer.domain.value_objects.review_item_status import ReviewItemStatus


class FailClosedProjection:
    """Build open-item projections for abort and verified-result paths."""

    def non_blocking(self, survivors: list[ReviewItem]) -> list[ReviewItem]:
        """Keep only non-blocking survivors after verifier abort."""
        return [
            replace(item, status=ReviewItemStatus.OPEN)
            for item in survivors
            if not item.is_blocking
        ]

    def verified(
        self, survivors: list[ReviewItem], verified_indices: set[int]
    ) -> list[ReviewItem]:
        """Keep survivors whose indices were explicitly verified."""
        return [
            replace(item, status=ReviewItemStatus.OPEN)
            for index, item in enumerate(survivors)
            if index in verified_indices
        ]
