"""Pure policies for unresolved blocking review items."""

from __future__ import annotations

from dataclasses import replace

from ..entities.pull_request import PullRequest
from ..value_objects.code_review import CodeReview
from ..value_objects.review_verdict import ReviewVerdict


class BlockingReviewPolicy:
    """Reconcile blocker state and keep unresolved blockers fail closed."""

    def extract_ids(self, review: CodeReview) -> list[str]:
        """Return IDs of open review items whose severity is blocking."""
        return [
            item.id
            for item in review.items
            if item.is_open_blocking and item.id
        ]

    def apply(
        self, pr: PullRequest, review: CodeReview
    ) -> tuple[PullRequest, CodeReview]:
        """Apply blocker lifecycle changes and reconcile the review verdict."""
        blocking_ids = self.extract_ids(review)
        if pr.unresolved_blocking_ids:
            resolved = [
                item_id
                for item_id in pr.unresolved_blocking_ids
                if item_id not in blocking_ids
            ]
            if resolved:
                pr = pr.with_resolved_blocking(*resolved)
        if blocking_ids:
            pr = pr.with_unresolved_blocking(*blocking_ids)
        if (
            pr.unresolved_blocking_ids
            and review.verdict is not ReviewVerdict.CHANGES_REQUESTED
        ):
            review = replace(
                review,
                verdict=ReviewVerdict.CHANGES_REQUESTED,
                reason=self.unresolved_reason(pr.unresolved_blocking_ids, review),
            )
        return pr, review

    def unresolved_reason(
        self, unresolved_ids: frozenset[str], review: CodeReview
    ) -> str:
        """Build a reason listing each unresolved blocking item."""
        item_by_id = {item.id: item for item in review.items if item.id}
        lines = [
            "This PR cannot be approved because the following blocking issues remain unresolved:",
            "",
        ]
        for item_id in sorted(unresolved_ids):
            item = item_by_id.get(item_id)
            if item is None:
                lines.append(f"- **#{item_id}** (details from prior review)")
                continue
            location = f" ({item.file_path})" if item.file_path else ""
            lines.append(
                f"- **#{item_id}** [{item.severity.value}]"
                f" {item.description}{location}"
            )
        return "\n".join(lines)
