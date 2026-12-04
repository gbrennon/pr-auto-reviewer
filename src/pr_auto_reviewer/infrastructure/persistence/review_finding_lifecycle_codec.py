"""JsonFilePullRequestRepository — persistence adapter for PullRequest aggregate.

Implements PullRequestRepositoryPort. Replaces the STATE_FILE bash script approach
with atomic writes and structured deserialization.
"""

from __future__ import annotations

import logging

from ...domain.value_objects.review_finding_lifecycle import ReviewFindingLifecycle
from ...domain.value_objects.review_finding_status import ReviewFindingStatus
from ...domain.value_objects.review_finding_transition import ReviewFindingTransition

logger = logging.getLogger(__name__)

_STATE_KEY_SEPARATOR = "/"


class ReviewFindingLifecycleCodec:
    """Serialize and deserialize review-item lifecycle projections."""

    def serialize(self, lifecycle: ReviewFindingLifecycle) -> dict:
        """Serialize a lifecycle projection into JSON-compatible data."""
        return {
            "item_id": lifecycle.item_id,
            "status": lifecycle.status.value,
            "first_seen_sha": lifecycle.first_seen_sha,
            "last_audited_sha": lifecycle.last_audited_sha,
            "status_explanation": lifecycle.status_explanation,
            "transitions": [
                {
                    "from_status": (
                        transition.from_status.value
                        if transition.from_status is not None
                        else None
                    ),
                    "to_status": transition.to_status.value,
                    "commit_sha": transition.commit_sha,
                    "explanation": transition.explanation,
                }
                for transition in lifecycle.transitions
            ],
        }

    def deserialize(self, raw_lifecycle: dict) -> ReviewFindingLifecycle:
        """Deserialize a lifecycle projection from persisted JSON data."""
        transitions = tuple(
            ReviewFindingTransition(
                from_status=(
                    ReviewFindingStatus(raw_transition["from_status"])
                    if raw_transition.get("from_status") is not None
                    else None
                ),
                to_status=ReviewFindingStatus(raw_transition["to_status"]),
                commit_sha=raw_transition.get("commit_sha", ""),
                explanation=raw_transition.get("explanation", ""),
            )
            for raw_transition in raw_lifecycle.get("transitions", [])
        )
        return ReviewFindingLifecycle(
            item_id=raw_lifecycle.get("item_id", ""),
            status=ReviewFindingStatus(raw_lifecycle.get("status", "created")),
            first_seen_sha=raw_lifecycle.get("first_seen_sha", ""),
            last_audited_sha=raw_lifecycle.get("last_audited_sha", ""),
            status_explanation=raw_lifecycle.get("status_explanation", ""),
            transitions=transitions,
        )

