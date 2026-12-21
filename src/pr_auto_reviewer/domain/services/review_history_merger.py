"""Merge current review records with audited historical evidence."""

from __future__ import annotations

from dataclasses import replace

from ..entities.review_finding import ReviewFinding
from ..value_objects.code_review import CodeReview
from ..value_objects.review_audit_result import ReviewAuditResult
from ..value_objects.review_verdict import ReviewVerdict
from ..value_objects.sub_review_guardrails import SubReviewGuardrails
from .review_finding_factory import ReviewFindingFactory
from .review_history_entry_merger import ReviewHistoryEntryMerger


class ReviewHistoryMerger:
    """Merge audited records while retaining lifecycle and identity semantics."""

    def __init__(self) -> None:
        self._entry_merger = ReviewHistoryEntryMerger()

    def merge(
        self,
        review: CodeReview,
        audit: ReviewAuditResult | None,
        reserved_ids: frozenset[str],
        review_contains_audit: bool = False,
    ) -> CodeReview:
        """Return *review* merged with audited records and fresh entries."""
        audited_items, audited_suggestions = (
            (audit.items, audit.suggestions) if audit else ((), ())
        )
        historical_ids = {
            item.id for item in (*audited_items, *audited_suggestions) if item.id
        }
        reserved = set(reserved_ids) | historical_ids
        fresh_items = self._entry_merger.merge(
            review.items,
            audited_items,
            reserved,
            review_contains_audit,
        )
        fresh_suggestions = self._entry_merger.merge(
            review.suggestions,
            audited_suggestions,
            reserved,
            review_contains_audit,
        )
        praise = self._merge_praise(review.praise, reserved)
        merged_items = list(audited_items) + fresh_items
        merged_suggestions = list(audited_suggestions) + fresh_suggestions
        derived_verdict = SubReviewGuardrails().verdict_for(merged_items)
        verdict = (
            ReviewVerdict.CHANGES_REQUESTED
            if review.verdict is ReviewVerdict.CHANGES_REQUESTED
            else derived_verdict
        )
        return replace(
            review,
            items=merged_items,
            suggestions=merged_suggestions,
            praise=praise,
            verdict=verdict,
            audit_sha=audit.audit_sha if audit else review.audit_sha,
        )

    def _merge_praise(
        self,
        entries: list[ReviewFinding],
        reserved: set[str],
    ) -> list[ReviewFinding]:
        praise = []
        for entry in entries:
            if not entry.id or entry.id in reserved:
                entry = replace(
                    entry, id=ReviewFindingFactory.generate_id(frozenset(reserved))
                )
            reserved.add(entry.id)
            praise.append(entry)
        return praise
