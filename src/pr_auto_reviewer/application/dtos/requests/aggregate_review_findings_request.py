"""Primitive input data for aggregating review findings."""

from dataclasses import dataclass

from pr_auto_reviewer.application.dtos.primitive_json import JsonObject


@dataclass(frozen=True)
class AggregateReviewFindingsRequest:
    """Aggregate review items and phase metadata without domain objects."""

    items: tuple[JsonObject, ...]
    model_used: str
    phase_result: JsonObject | None = None
    suggestions_phase_result: JsonObject | None = None
    repo_name: str = ""
    pr_id: str = ""
    repo_path: str | None = None
    changed_files: tuple[str, ...] | None = None
