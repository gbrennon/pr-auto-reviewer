"""Primitive input data for a multi-phase review."""

from __future__ import annotations

from dataclasses import dataclass

from pr_auto_reviewer.application.dtos.primitive_json import JsonObject
from pr_auto_reviewer.domain.value_objects.review_execution_control import (
    ReviewExecutionControl,
)


@dataclass(frozen=True)
class RunMultiPhaseReviewRequest:
    """Describe a review plan without domain objects or filesystem paths."""

    phases: tuple[JsonObject, ...]
    methodology: str
    repo_path: str
    changed_files: tuple[str, ...]
    model: str
    review_session: str
    suggestions_phase_id: str | None = None
    manager_brief: str = ""
    base_sha: str = ""
    existing_item_ids: tuple[str, ...] = ()
    prior_items: tuple[JsonObject, ...] = ()
    prior_suggestions: tuple[JsonObject, ...] = ()
    execution_control: ReviewExecutionControl | None = None
