"""Lossless historical review-record merging."""

from __future__ import annotations

from dataclasses import replace

from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.review_finding_status import (
    ReviewFindingStatus,
)
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict
from pr_auto_reviewer.domain.value_objects.sub_review_guardrails import (
    SubReviewGuardrails,
)


class HistoricalRecordMerger:
    """Merge current results with prior item and suggestion records."""

    def merge(
        self,
        review: CodeReview,
        prior_items: tuple[ReviewFinding, ...] | list[ReviewFinding] = (),
        prior_suggestions: tuple[ReviewFinding, ...] | list[ReviewFinding] = (),
    ) -> CodeReview:
        """Retain prior records without crossing item/suggestion sections."""
        historical_findings = list(prior_items)
        historical_suggestions = list(prior_suggestions)
        items = self._merge_items(review.items, historical_findings)
        suggestions = self._merge_suggestions(
            review.suggestions, historical_suggestions
        )
        return replace(
            review,
            items=items,
            suggestions=suggestions,
            verdict=self._reconcile_verdict(review.verdict, items),
        )

    def _merge_items(
        self, current: list[ReviewFinding], historical: list[ReviewFinding]
    ) -> list[ReviewFinding]:
        item_keys = self._record_keys(historical)
        resolved_keys = {
            self._content_key(item) for item in historical if not item.is_active
        }
        return historical + self._eligible_items(current, item_keys, resolved_keys)

    def _eligible_items(
        self,
        current: list[ReviewFinding],
        item_keys: set[tuple[str | None, str | None, str]],
        resolved_keys: set[tuple[str | None, str]],
    ) -> list[ReviewFinding]:
        return [
            self._prepare_fresh(item)
            for item in current
            if self._record_key(item) not in item_keys
            and self._content_key(item) not in resolved_keys
        ]

    def _merge_suggestions(
        self, current: list[ReviewFinding], historical: list[ReviewFinding]
    ) -> list[ReviewFinding]:
        suggestion_keys = self._record_keys(historical)
        return historical + [
            self._prepare_fresh(item)
            for item in current
            if self._record_key(item) not in suggestion_keys
        ]

    def _record_keys(
        self, items: list[ReviewFinding]
    ) -> set[tuple[str | None, str | None, str]]:
        return {self._record_key(item) for item in items}

    def _prepare_fresh(self, item: ReviewFinding) -> ReviewFinding:
        if item.status is not ReviewFindingStatus.OPEN:
            return item
        return replace(
            item,
            status=ReviewFindingStatus.CREATED,
            status_explanation=(
                item.status_explanation or "First appearance in review"
            ),
        )

    def _record_key(
        self, item: ReviewFinding
    ) -> tuple[str | None, str | None, str]:
        return item.id, item.file_path, item.description

    def _content_key(
        self, item: ReviewFinding
    ) -> tuple[str | None, str]:
        return item.file_path, " ".join(item.description.split()).casefold()

    def _reconcile_verdict(self,
        verdict: ReviewVerdict, items: list[ReviewFinding]
    ) -> ReviewVerdict:
        guardrail_verdict = SubReviewGuardrails().verdict_for(items)
        if guardrail_verdict is ReviewVerdict.CHANGES_REQUESTED:
            return ReviewVerdict.CHANGES_REQUESTED
        return verdict
