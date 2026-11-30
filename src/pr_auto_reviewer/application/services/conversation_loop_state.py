"""Mutable state for one agent conversation loop."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pr_auto_reviewer.domain.value_objects.conversation_guardrails import (
    ConversationGuardrails,
)
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.tool_result import ToolResult


@dataclass
class _ConversationLoopState:
    """Track mutable orchestration state outside the conversation loop."""

    messages: list[ConversationMessage]
    guardrails: ConversationGuardrails
    seen_tool_calls: set[tuple[str, str]]
    read_file_paths: set[str]
    read_file_results: dict[tuple[str, str], ToolResult]
    accumulated_praise: list[dict[str, Any]]
    accumulated_suggestions: list[dict[str, Any]]
    consecutive_blocks: int
    verdict_nudged: bool
    coverage_autofill_attempted: bool
    read_file_count: int
    run_snippet_count: int
    repeated_tool_call_streak: int
    read_file_replays: dict[tuple[str, str], int]
