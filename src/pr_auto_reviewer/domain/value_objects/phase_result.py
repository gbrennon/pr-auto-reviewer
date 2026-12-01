"""PhaseResult — items and metadata from a single review phase conversation."""

from __future__ import annotations

from dataclasses import dataclass, field

from pr_auto_reviewer.domain.entities.review_item import ReviewItem
from pr_auto_reviewer.domain.value_objects.review_item_rejection import (
    ReviewItemRejection,
)

@dataclass(frozen=True)
class PhaseResult:
    """Items and metadata from a single review phase conversation.

    Carries LLM-extracted verdict, reason, summary, suggestions, and
    praise alongside the validated ReviewItem list. File-level read evidence
    records which readable changed files were inspected before the verdict.
    """

    items: list[ReviewItem] = field(default_factory=list)
    llm_verdict: str | None = None
    llm_reason: str = ""
    llm_summary: str = ""
    llm_suggestions: list[dict[str, str]] = field(default_factory=list)
    llm_praise: list[dict[str, str]] = field(default_factory=list)
    turn_count: int = 0
    read_file_calls: int = 0
    read_file_paths: tuple[str, ...] = ()
    run_snippet_calls: int = 0
    unread_changed_files: tuple[str, ...] = ()
    skip_reasons: list[str] = field(default_factory=list)
    rejections: tuple[ReviewItemRejection, ...] = ()
    coverage_gaps: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        """Normalize immutable evidence collections."""
        object.__setattr__(self, "rejections", tuple(self.rejections))
        object.__setattr__(self, "coverage_gaps", tuple(self.coverage_gaps))
