"""Convert ReviewFinding values to JSON-shaped application payloads."""

from __future__ import annotations

from pr_auto_reviewer.application.dtos.primitive_json import JsonObject, JsonValue
from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding


class ReviewFindingPayloadCodec:
    """Serialize and restore every ReviewFinding field."""

    @classmethod
    def to_payload(cls, item: ReviewFinding) -> JsonObject:
        """Return one review item as primitive JSON-shaped data."""
        return {
            "severity": item.severity.value,
            "category": item.category.value,
            "file_path": item.file_path,
            "description": item.description,
            "line": item.line,
            "id": item.id,
            "current_code": item.current_code,
            "suggested_fix": item.suggested_fix,
            "root_cause": item.root_cause,
            "reproduction": item.reproduction,
            "acceptance_criteria": item.acceptance_criteria,
            "detection_method": item.detection_method,
            "status": item.status.value,
            "status_explanation": item.status_explanation,
        }

    @classmethod
    def from_payload(cls, payload: JsonObject) -> ReviewFinding:
        """Restore one review item from primitive JSON-shaped data."""
        return ReviewFinding(
            severity=cls._text(payload.get("severity")),
            category=cls._text(payload.get("category")),
            file_path=cls._optional_text(payload.get("file_path")),
            description=cls._text(payload.get("description")),
            line=cls._text(payload.get("line")),
            id=cls._text(payload.get("id")),
            current_code=cls._text(payload.get("current_code")),
            suggested_fix=cls._text(payload.get("suggested_fix")),
            root_cause=cls._text(payload.get("root_cause")),
            reproduction=cls._text(payload.get("reproduction")),
            acceptance_criteria=cls._text(payload.get("acceptance_criteria")),
            detection_method=cls._text(payload.get("detection_method")),
            status=cls._text(payload.get("status")) or "open",
            status_explanation=cls._text(payload.get("status_explanation")),
        )

    @staticmethod
    def _text(value: JsonValue) -> str:
        """Read a string payload value while preserving missing defaults."""
        return value if isinstance(value, str) else ""

    @staticmethod
    def _optional_text(value: JsonValue) -> str | None:
        """Read an optional string payload value without coercion."""
        return value if isinstance(value, str) or value is None else ""
