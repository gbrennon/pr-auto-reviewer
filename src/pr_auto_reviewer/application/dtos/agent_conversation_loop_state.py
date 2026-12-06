"""Mutable state accumulated while an agent conversation runs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pr_auto_reviewer.domain.value_objects.conversation_guardrails import (
    ConversationGuardrails,
)
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.conversation_turn_state_machine import (
    ConversationTurnStateMachine,
)
from pr_auto_reviewer.domain.value_objects.tool_result import ToolResult

from .agent_conversation_coverage_facts import CoverageFacts


@dataclass
class ConversationLoopState:
    """Mutable state accumulated while a conversation is running."""

    messages: list[ConversationMessage]
    guardrails: ConversationGuardrails
    coverage: CoverageFacts
    seen_tool_calls: set[tuple[str, str]]
    read_file_results: dict[tuple[str, str], ToolResult]
    accumulated_praise: list[dict[str, Any]]
    accumulated_suggestions: list[dict[str, Any]]
    consecutive_blocks: int
    verdict_nudged: bool
    coverage_autofill_attempted: bool
    run_snippet_count: int
    repeated_tool_call_streak: int

    read_file_replays: dict[tuple[str, str], int]
    last_verdict: Any | None
    turn_state: ConversationTurnStateMachine

