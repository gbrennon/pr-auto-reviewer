"""Merge fresh review entries against active history."""

from __future__ import annotations

from dataclasses import replace

from ..entities.review_item import ReviewItem
from ..value_objects.review_item_status import ReviewItemStatus
from .review_history_entry_identity import ReviewHistoryEntryIdentity
from .review_item_factory import ReviewItemFactory


class ReviewHistoryEntryMerger:
    """Merge fresh entries while suppressing active historical identities."""

    def __init__(self) -> None:
        self._identity = ReviewHistoryEntryIdentity()

    def merge(
        self,
        entries: list[ReviewItem],
        audited: tuple[ReviewItem, ...],
        reserved: set[str],
        include_keys: bool,
    ) -> list[ReviewItem]:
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
        records: tuple[ReviewItem, ...],
        include_keys: bool,
    ) -> tuple[set[str], set[tuple[str, str]], set[tuple[str, tuple[str, str]]]]:
        active_ids: set[str] = set()
        active_signatures: set[tuple[str, str]] = set()
        audited_keys: set[tuple[str, tuple[str, str]]] = set()
        for record in records:
            if not record.status.is_active:
                continue
            if record.id:
                active_ids.add(record.id)
            signature = self._identity.signature(record)
            active_signatures.add(signature)
            if include_keys:
                audited_keys.add((record.id, signature))
        return active_ids, active_signatures, audited_keys

    def _skip_entry(
        self,
        entry: ReviewItem,
        active_state: tuple[
            set[str], set[tuple[str, str]], set[tuple[str, tuple[str, str]]]
        ],
    ) -> bool:
        active_ids, active_signatures, audited_keys = active_state
        signature = self._identity.signature(entry)
        return (
            (entry.id, signature) in audited_keys
            or entry.id in active_ids
            or signature in active_signatures
        )

    def _prepare_item(
        self,
        entry: ReviewItem,
        reserved: set[str],
    ) -> ReviewItem:
        item = replace(
            entry,
            status=ReviewItemStatus.CREATED,
            status_explanation=entry.status_explanation or "First appearance in review",
        )
        if not item.id or item.id in reserved:
            item = replace(
                item, id=ReviewItemFactory.generate_id(frozenset(reserved))
            )
        return item
