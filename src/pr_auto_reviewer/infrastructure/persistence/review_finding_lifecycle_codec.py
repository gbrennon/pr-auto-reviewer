"""JsonFilePullRequestRepository — persistence adapter for PullRequest aggregate.

Implements PullRequestRepositoryPort. Replaces the STATE_FILE bash script approach
with atomic writes and structured deserialization.
"""

from __future__ import annotations

from ...domain.exceptions import RepositoryCorruptedError
from ...domain.value_objects.review_finding_lifecycle import ReviewFindingLifecycle
from ...domain.value_objects.review_finding_status import ReviewFindingStatus
from ...domain.value_objects.review_finding_transition import ReviewFindingTransition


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
        try:
            if not isinstance(raw_lifecycle, dict):
                raise TypeError("lifecycle payload must be an object")
            transitions_raw = raw_lifecycle.get("transitions", [])
            if not isinstance(transitions_raw, list):
                raise TypeError("lifecycle transitions must be a list")
            transitions = tuple(
                self._deserialize_transition(raw_transition)
                for raw_transition in transitions_raw
            )
            return ReviewFindingLifecycle(
                item_id=self._required_text(raw_lifecycle, "item_id"),
                status=self._status(raw_lifecycle, "status"),
                first_seen_sha=self._required_text(
                    raw_lifecycle, "first_seen_sha"
                ),
                last_audited_sha=self._required_text(
                    raw_lifecycle, "last_audited_sha"
                ),
                status_explanation=self._optional_text(
                    raw_lifecycle, "status_explanation"
                ),
                transitions=transitions,
            )
        except RepositoryCorruptedError:
            raise
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise RepositoryCorruptedError(
                f"Persisted lifecycle is malformed: {exc}"
            ) from exc

    def _deserialize_transition(
        self, raw_transition: object
    ) -> ReviewFindingTransition:
        if not isinstance(raw_transition, dict):
            raise TypeError("lifecycle transition must be an object")
        from_status = raw_transition.get("from_status")
        if from_status is not None and not isinstance(from_status, str):
            raise TypeError("transition from_status must be a string or null")
        to_status = raw_transition["to_status"]
        if not isinstance(to_status, str):
            raise TypeError("transition to_status must be a string")
        return ReviewFindingTransition(
            from_status=(
                ReviewFindingStatus(from_status)
                if from_status is not None
                else None
            ),
            to_status=ReviewFindingStatus(to_status),
            commit_sha=self._required_text(raw_transition, "commit_sha"),
            explanation=self._optional_text(raw_transition, "explanation"),
        )

    def _status(
        self, raw_lifecycle: dict, field: str
    ) -> ReviewFindingStatus:
        value = self._required_text(raw_lifecycle, field)
        return ReviewFindingStatus(value)

    def _required_text(self, raw: dict, field: str) -> str:
        value = raw[field]
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field} must be a non-empty string")
        return value

    def _optional_text(self, raw: dict, field: str) -> str:
        value = raw.get(field, "")
        if not isinstance(value, str):
            raise TypeError(f"{field} must be a string")
        return value

