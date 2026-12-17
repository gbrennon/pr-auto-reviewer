"""Merge fresh review entries against active history."""

from __future__ import annotations

from dataclasses import replace

from ..entities.review_finding import ReviewFinding
from ..value_objects.review_finding_status import ReviewFindingStatus
from .review_finding_factory import ReviewFindingFactory
from .review_history_entry_identity import ReviewHistoryEntryIdentity


class ReviewHistoryEntryMerger:
    """Merge fresh entries while suppressing active historical identities."""

    def __init__(self) -> None:
        self._identity = ReviewHistoryEntryIdentity()

    def merge(
        self,
        entries: list[ReviewFinding],
        audited: tuple[ReviewFinding, ...],
        reserved: set[str],
        include_keys: bool,
    ) -> list[ReviewFinding]:
        """Return fresh entries after active-history suppression."""
        active_state = self._active_records(audited, include_keys)
        result = []
        for entry in entries:
            if self._skip_entry(entry, active_state):
                continue
            item = self._prepare_item(entry, reserved)
            reserved.add(item.id)
            result.append(item)
        return result

    def _active_records(
        self,
        records: tuple[ReviewFinding, ...],
        include_keys: bool,
    ) -> tuple[
        set[str],
        set[tuple[str, str]],
        set[tuple[str, tuple[str, str]]],
        set[str],
        set[tuple[str, str]],
    ]:
        active_ids: set[str] = set()
        active_signatures: set[tuple[str, str]] = set()
        audited_keys: set[tuple[str, tuple[str, str]]] = set()
        dismissed_ids: set[str] = set()
        dismissed_signatures: set[tuple[str, str]] = set()
        for record in records:
            signature = self._identity.signature(record)
            if record.status is ReviewFindingStatus.DISMISSED:
                if record.id:
                    dismissed_ids.add(record.id)
                dismissed_signatures.add(signature)
                continue
            if not record.status.is_active:
                continue
            if record.id:
                active_ids.add(record.id)
            active_signatures.add(signature)
            if include_keys:
                audited_keys.add((record.id, signature))
        return (
            active_ids,
            active_signatures,
            audited_keys,
            dismissed_ids,
            dismissed_signatures,
        )

    def _skip_entry(
        self,
        entry: ReviewFinding,
        active_state: tuple[
            set[str],
            set[tuple[str, str]],
            set[tuple[str, tuple[str, str]]],
            set[str],
            set[tuple[str, str]],
        ],
    ) -> bool:
        (
            active_ids,
            active_signatures,
            audited_keys,
            dismissed_ids,
            dismissed_signatures,
        ) = active_state
        signature = self._identity.signature(entry)
        return (
            (entry.id, signature) in audited_keys
            or entry.id in active_ids
            or signature in active_signatures
            or entry.id in dismissed_ids
            or signature in dismissed_signatures
        )

    def _prepare_item(
        self,
        entry: ReviewFinding,
        reserved: set[str],
    ) -> ReviewFinding:
        item = replace(
            entry,
            status=ReviewFindingStatus.CREATED,
            status_explanation=entry.status_explanation or "First appearance in review",
        )
        if not item.id or item.id in reserved:
            item = replace(
                item, id=ReviewFindingFactory.generate_id(frozenset(reserved))
            )
        return item
