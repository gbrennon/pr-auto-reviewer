"""Primitive output data from one agent conversation."""

from __future__ import annotations

from dataclasses import dataclass

from pr_auto_reviewer.application.dtos.primitive_json import JsonObject


@dataclass(frozen=True)
class RunAgentConversationResponse:
    """Represent a complete PhaseResult without domain objects."""

    items: tuple[JsonObject, ...]
    llm_verdict: str | None
    llm_reason: str
    llm_summary: str
    llm_suggestions: tuple[JsonObject, ...]
    llm_praise: tuple[JsonObject, ...]
    turn_count: int
    read_file_calls: int
    read_file_paths: tuple[str, ...]
    run_snippet_calls: int
    unread_changed_files: tuple[str, ...]
    skip_reasons: tuple[str, ...]
    rejections: tuple[JsonObject, ...]
    coverage_gaps: tuple[str, ...]
    tool_actions: tuple[str, ...] = ()
