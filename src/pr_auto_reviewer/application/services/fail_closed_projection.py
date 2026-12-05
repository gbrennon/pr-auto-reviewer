"""Materialize fail-closed verifier survivor projections."""

from __future__ import annotations

from dataclasses import replace

from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.value_objects.review_finding_status import (
    ReviewFindingStatus,
)


class FailClosedProjection:
    """Build open-item projections for abort and verified-result paths."""

    def non_blocking(self, survivors: list[ReviewFinding]) -> list[ReviewFinding]:
        """Keep only non-blocking survivors after verifier abort."""
        return [
            replace(item, status=ReviewFindingStatus.OPEN)
            for item in survivors
            if not item.is_blocking
        ]

    def verified(
        self, survivors: list[ReviewFinding], verified_indices: set[int]
    ) -> list[ReviewFinding]:
        """Keep survivors whose indices were explicitly verified."""
        return [
            replace(item, status=ReviewFindingStatus.OPEN)
            for index, item in enumerate(survivors)
            if index in verified_indices
        ]
