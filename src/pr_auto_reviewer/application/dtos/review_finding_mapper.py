"""Map review-item entities to and from primitive JSON objects."""

from __future__ import annotations

from pr_auto_reviewer.application.dtos.primitive_json import JsonObject, JsonValue
from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding


class ReviewFindingMapper:
    """Translate review-item entities at application boundaries."""

    def to_json(self, item: ReviewFinding) -> JsonObject:
        """Return every persisted item field as primitive data."""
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

    def from_json(self, data: JsonObject) -> ReviewFinding:
        """Reconstruct a review item from its primitive representation."""
        return ReviewFinding(
            severity=self._text(data.get("severity")),
            category=self._text(data.get("category")),
            file_path=self._path(data.get("file_path")),
            description=self._text(data.get("description")),
            line=self._text(data.get("line")),
            id=self._text(data.get("id")),
            current_code=self._text(data.get("current_code")),
            suggested_fix=self._text(data.get("suggested_fix")),
            root_cause=self._text(data.get("root_cause")),
            reproduction=self._text(data.get("reproduction")),
            acceptance_criteria=self._text(data.get("acceptance_criteria")),
            detection_method=self._text(data.get("detection_method")),
            status=self._text(data.get("status")),
            status_explanation=self._text(data.get("status_explanation")),
        )

    def _text(self, value: JsonValue) -> str:
        return value if isinstance(value, str) else "" if value is None else str(value)

    def _path(self, value: JsonValue) -> str | None:
        return value if isinstance(value, str) else None
