"""JsonFilePullRequestRepository — persistence adapter for PullRequest aggregate.

Implements PullRequestRepositoryPort. Replaces the STATE_FILE bash script approach
with atomic writes and structured deserialization.
"""

from __future__ import annotations

from ...domain.entities.review_finding import ReviewFinding
from ...domain.exceptions import DomainError, RepositoryCorruptedError
from ...domain.value_objects.issue_category import IssueCategory
from ...domain.value_objects.item_severity import ItemSeverity

_CATEGORY_ALIASES = {
    "architecture": "design",
    "solid": "design",
    "doc": "docs",
    "tests": "test",
    "correctness": "bug",
    "safety": "security",
    "best-practices": "quality",
    "error-handling": "bug",
    "concurrency": "bug",
}


class ReviewFindingCodec:
    """Serialize and deserialize ``ReviewFinding`` to and from JSON dicts."""

    def serialize(self, item: ReviewFinding) -> dict:
        return {
            "id": item.id,
            "severity": item.severity.value,
            "category": item.category.value,
            "file_path": item.file_path,
            "description": item.description,
            "line": item.line,
            "current_code": item.current_code,
            "suggested_fix": item.suggested_fix,
            "root_cause": item.root_cause,
            "reproduction": item.reproduction,
            "acceptance_criteria": item.acceptance_criteria,
            "detection_method": item.detection_method,
            "status": item.status.value,
            "status_explanation": item.status_explanation,
        }

    def deserialize(
        self, raw_item: dict, *, allow_empty_id: bool = False
    ) -> ReviewFinding:
        try:
            if not isinstance(raw_item, dict):
                raise TypeError("review item payload must be an object")
            item_id = (
                raw_item.get("id", "")
                if allow_empty_id
                else self._required_text(raw_item, "id")
            )
            if not isinstance(item_id, str):
                raise TypeError("id must be a string")
            description = self._required_text(
                raw_item, "description"
            )
            severity = self._severity(raw_item)
            category = self._category(raw_item)
            file_path = raw_item.get("file_path")
            if file_path is not None and not isinstance(file_path, str):
                raise TypeError("file_path must be a string or null")
            return ReviewFinding(
                severity=severity,
                category=category,
                file_path=file_path,
                description=description,
                id=item_id,
                line=self._optional_text(raw_item, "line"),
                current_code=self._optional_text(raw_item, "current_code"),
                suggested_fix=self._optional_text(raw_item, "suggested_fix"),
                root_cause=self._optional_text(raw_item, "root_cause"),
                reproduction=self._optional_text(raw_item, "reproduction"),
                acceptance_criteria=self._optional_text(
                    raw_item, "acceptance_criteria"
                ),
                detection_method=self._optional_text(
                    raw_item, "detection_method"
                ),
                status=raw_item.get("status", "open"),
                status_explanation=self._optional_text(
                    raw_item, "status_explanation"
                ),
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
                f"Persisted review item is malformed: {exc}"
            ) from exc

    def _optional_text(self, raw_item: dict, field: str) -> str:
        value = raw_item.get(field, "")
        if not isinstance(value, str):
            raise TypeError(f"{field} must be a string")
        return value

    def _required_text(self, raw_item: dict, field: str) -> str:
        value = raw_item[field]
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field} must be a non-empty string")
        return value

    def _severity(self, raw_item: dict) -> ItemSeverity:
        value = raw_item["severity"]
        if not isinstance(value, str) or not ItemSeverity.accepts(value):
            raise ValueError(f"invalid severity: {value}")
        return ItemSeverity.from_value(value)

    def _category(self, raw_item: dict) -> IssueCategory:
        value = raw_item["category"]
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"invalid category: {value}")
        normalized = value.strip().lower()
        valid = {category.value for category in IssueCategory}
        if normalized not in valid and normalized not in _CATEGORY_ALIASES:
            raise ValueError(f"invalid category: {value}")
        return IssueCategory.from_value(normalized)
