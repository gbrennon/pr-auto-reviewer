"""JsonFilePullRequestRepository — persistence adapter for PullRequest aggregate.

Implements PullRequestRepositoryPort. Replaces the STATE_FILE bash script approach
with atomic writes and structured deserialization.
"""

from __future__ import annotations

from ...domain.entities.review_finding import ReviewFinding
from ...domain.exceptions import DomainError, RepositoryCorruptedError
from ...domain.value_objects.code_review import CodeReview
from ...domain.value_objects.review_verdict import ReviewVerdict
from .review_finding_codec import ReviewFindingCodec


class CodeReviewCodec:
    """Serialize and deserialize ``CodeReview`` to and from JSON dicts."""

    def __init__(self) -> None:
        self._finding_codec = ReviewFindingCodec()

    def serialize(self, review: CodeReview) -> dict:
        return {
            "verdict": review.verdict.value,
            "summary": review.summary,
            "reason": review.reason,
            "model_used": review.model_used,
            "items": [self._finding_codec.serialize(i) for i in review.items],
            "suggestions": [
                self._finding_codec.serialize(s) for s in review.suggestions
            ],
            "praise": [self._finding_codec.serialize(p) for p in review.praise],
        }

    def deserialize(
        self, raw: dict, *, allow_empty_ids: bool = False
    ) -> CodeReview:
        try:
            if not isinstance(raw, dict):
                raise TypeError("review payload must be an object")
            verdict = self._resolve_verdict(raw["verdict"])
            reason = self._required_text(raw, "reason")
            summary = self._required_text(raw, "summary")
            model_used = self._required_text(raw, "model_used")
            items = self._deserialize_collection(raw, "items", allow_empty_ids)
            suggestions = self._deserialize_collection(
                raw, "suggestions", allow_empty_ids
            )
            praise = self._deserialize_collection(raw, "praise", allow_empty_ids)
            return CodeReview(
                verdict=verdict,
                reason=reason,
                summary=summary,
                model_used=model_used,
                items=items,
                suggestions=suggestions,
                praise=praise,
            )
        except RepositoryCorruptedError:
            raise
        except (
            AttributeError,
            DomainError,
            KeyError,
            TypeError,
            ValueError,
        ) as exc:
            raise RepositoryCorruptedError(
                f"Persisted review is malformed: {exc}"
            ) from exc

    def _required_text(self, raw: dict, field: str) -> str:
        value = raw[field]
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field} must be a non-empty string")
        return value

    def _resolve_verdict(self, raw_verdict: object) -> ReviewVerdict:
        if not isinstance(raw_verdict, str) or not raw_verdict.strip():
            raise ValueError("verdict must be a non-empty string")
        try:
            verdict = ReviewVerdict(raw_verdict.strip().lower())
        except ValueError as exc:
            raise ValueError(f"unknown verdict: {raw_verdict}") from exc
        if verdict is ReviewVerdict.COMMENTED:
            raise ValueError("commented is not a persisted review verdict")
        return verdict

    def _deserialize_collection(
        self, raw: dict, field: str, allow_empty_ids: bool
    ) -> list[ReviewFinding]:
        collection = raw[field]
        if not isinstance(collection, list):
            raise TypeError(f"{field} must be a list")
        return [
            self._finding_codec.deserialize(item, allow_empty_id=allow_empty_ids)
            for item in collection
        ]
