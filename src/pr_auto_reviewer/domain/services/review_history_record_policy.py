"""Project historical review record identities and descriptions."""

from __future__ import annotations

from ..entities.pull_request import PullRequest
from ..entities.review_finding import ReviewFinding
from ..value_objects.review_audit_result import ReviewAuditResult


class ReviewHistoryRecordPolicy:
    """Provide pure identity and description projections for review history."""

    def historical_ids(self, pr: PullRequest) -> frozenset[str]:
        """Return every ID reserved by persisted evidence and lifecycles."""
        ids = self._record_ids(
            (*pr.historical_findings(), *pr.historical_suggestions())
        )
        ids.update(self._review_ids(pr))
        ids.update(
            lifecycle.item_id
            for lifecycle in pr.lifecycles
            if lifecycle.item_id
        )
        return frozenset(ids)

    def audit_covers_history(
        self, pr: PullRequest, audit: ReviewAuditResult
    ) -> bool:
        """Return whether an audit result includes every identified record."""
        records = (*pr.historical_findings(), *pr.historical_suggestions())
        if any(not record.id for record in records):
            return False
        actual = self._record_ids((*audit.items, *audit.suggestions))
        return self._record_ids(records) <= actual

    def augment_description(
        self, description: str | None, pr: PullRequest
    ) -> str | None:
        """Append unresolved blocking records to the review description."""
        items = self._blocking_items(pr)
        if not items:
            return description
        lines = ["\n## Previously Unresolved Blocking Items", ""]
        for item in items:
            location = f" ({item.file_path})" if item.file_path else ""
            lines.append(
                f"- **#{item.id}** [{item.severity.value}]"
                f" {item.description}{location}"
            )
        lines.extend(("", "Please verify whether these items have been addressed in this update."))
        pending = "\n".join(lines)
        return f"{description}\n{pending}" if description else pending

    def _record_ids(self, records: tuple[ReviewFinding, ...]) -> set[str]:
        return {record.id for record in records if record.id}

    def _review_ids(self, pr: PullRequest) -> set[str]:
        records = tuple(
            item
            for review in pr.reviews
            for item in (*review.items, *review.suggestions, *review.praise)
        )
        return self._record_ids(records)

    def _blocking_items(self, pr: PullRequest) -> list[ReviewFinding]:
        return [
            item
            for review in pr.reviews
            for item in review.items
            if item.id and item.id in pr.unresolved_blocking_ids
        ]
