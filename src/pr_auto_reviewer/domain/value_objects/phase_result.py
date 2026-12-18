"""PhaseResult — items and metadata from a single review phase conversation."""

from __future__ import annotations

from dataclasses import dataclass, field

from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.review_finding_rejection import (
    ReviewFindingRejection,
)


@dataclass(frozen=True)
class PhaseResult:
    """Items and metadata from a single review phase conversation.

    Carries LLM-extracted verdict, reason, summary, suggestions, and
    praise alongside the validated ReviewFinding list. File-level read evidence
    records which readable changed files were inspected before the verdict.
    Tool-action evidence records bounded tool names in conversation order.
    """

    items: list[ReviewFinding] = field(default_factory=list)
    llm_verdict: str | None = None
    llm_reason: str = ""
    llm_summary: str = ""
    llm_suggestions: list[dict[str, str]] = field(default_factory=list)
    llm_praise: list[dict[str, str]] = field(default_factory=list)
    turn_count: int = 0
    read_file_calls: int = 0
    read_file_paths: tuple[str, ...] = ()
    run_snippet_calls: int = 0
    tool_actions: tuple[str, ...] = ()
    unread_changed_files: tuple[str, ...] = ()
    skip_reasons: list[str] = field(default_factory=list)
    rejections: tuple[ReviewFindingRejection, ...] = ()
    coverage_gaps: tuple[str, ...] = ()
    conversation_messages: tuple[ConversationMessage, ...] = ()

