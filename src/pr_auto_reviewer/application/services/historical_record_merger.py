"""Lossless historical review-record merging."""

from __future__ import annotations

from dataclasses import replace

from pr_auto_reviewer.domain.entities.review_item import ReviewItem
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict
from pr_auto_reviewer.domain.value_objects.sub_review_guardrails import (
    SubReviewGuardrails,
)


class HistoricalRecordMerger:
    """Merge current results with prior item and suggestion records."""

    def merge(
        self,
        review: CodeReview,
        prior_items: tuple[ReviewItem, ...] | list[ReviewItem] = (),
        prior_suggestions: tuple[ReviewItem, ...] | list[ReviewItem] = (),
    ) -> CodeReview:
        """Retain prior records without crossing item/suggestion sections."""
        historical_items = list(prior_items)
        historical_suggestions = list(prior_suggestions)
        items = self._merge_items(review.items, historical_items)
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
        self, current: list[ReviewItem], historical: list[ReviewItem]
    ) -> list[ReviewItem]:
        item_keys = self._record_keys(historical)
        resolved_keys = {
            self._content_key(item) for item in historical if not item.is_active
        }
        return historical + self._eligible_items(current, item_keys, resolved_keys)

    @staticmethod
    def _eligible_items(
        current: list[ReviewItem],
        item_keys: set[tuple[str | None, str | None, str]],
        resolved_keys: set[tuple[str | None, str]],
    ) -> list[ReviewItem]:
        return [
            item
            for item in current
            if HistoricalRecordMerger._record_key(item) not in item_keys
            and HistoricalRecordMerger._content_key(item) not in resolved_keys
        ]

    def _merge_suggestions(
        self, current: list[ReviewItem], historical: list[ReviewItem]
    ) -> list[ReviewItem]:
        suggestion_keys = self._record_keys(historical)
        return historical + [
            item
            for item in current
            if self._record_key(item) not in suggestion_keys
        ]

    @staticmethod
    def _record_keys(items: list[ReviewItem]) -> set[tuple[str | None, str | None, str]]:
        return {HistoricalRecordMerger._record_key(item) for item in items}

    @staticmethod
    def _record_key(item: ReviewItem) -> tuple[str | None, str | None, str]:
        return item.id, item.file_path, item.description

    @staticmethod
    def _content_key(item: ReviewItem) -> tuple[str | None, str]:
        return item.file_path, " ".join(item.description.split()).casefold()

    @staticmethod
    def _reconcile_verdict(
        verdict: ReviewVerdict, items: list[ReviewItem]
    ) -> ReviewVerdict:
        guardrail_verdict = SubReviewGuardrails().verdict_for(items)
        if guardrail_verdict is ReviewVerdict.CHANGES_REQUESTED:
            return ReviewVerdict.CHANGES_REQUESTED
        return verdict
