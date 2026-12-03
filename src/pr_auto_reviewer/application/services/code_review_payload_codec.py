"""Convert CodeReview values to JSON-shaped application payloads."""

from __future__ import annotations

from pr_auto_reviewer.application.dtos.primitive_json import JsonObject, JsonValue
from pr_auto_reviewer.application.services.review_item_payload_codec import (
    ReviewItemPayloadCodec,
)
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict


class CodeReviewPayloadCodec:
    """Serialize and restore complete reviews around primitive item payloads."""

    @classmethod
    def to_payload(cls, review: CodeReview) -> JsonObject:
        """Return a complete review as primitive JSON-shaped data."""
        return {
            "verdict": review.verdict.value,
            "reason": review.reason,
            "summary": review.summary,
            "items": [ReviewItemPayloadCodec.to_payload(item) for item in review.items],
            "suggestions": [
                ReviewItemPayloadCodec.to_payload(item) for item in review.suggestions
            ],
            "praise": [
                ReviewItemPayloadCodec.to_payload(item) for item in review.praise
            ],
            "model_used": review.model_used,
        }

    @classmethod
    def from_payload(cls, payload: JsonObject) -> CodeReview:
        """Restore a complete review from primitive JSON-shaped data."""
        return CodeReview(
            verdict=ReviewVerdict(cls._text(payload.get("verdict"))),
            reason=cls._text(payload.get("reason")),
            summary=cls._text(payload.get("summary")),
            items=[
                ReviewItemPayloadCodec.from_payload(entry)
                for entry in cls._objects(payload.get("items"))
            ],
            suggestions=[
                ReviewItemPayloadCodec.from_payload(entry)
                for entry in cls._objects(payload.get("suggestions"))
            ],
            praise=[
                ReviewItemPayloadCodec.from_payload(entry)
                for entry in cls._objects(payload.get("praise"))
            ],
            model_used=cls._text(payload.get("model_used")),
        )

    @staticmethod
    def _text(value: JsonValue) -> str:
        """Read one string review field."""
        return value if isinstance(value, str) else ""

    @staticmethod
    def _objects(value: JsonValue) -> list[JsonObject]:
        """Read a JSON object collection or return an empty collection."""
        if not isinstance(value, list):
            return []
        return [entry for entry in value if isinstance(entry, dict)]
