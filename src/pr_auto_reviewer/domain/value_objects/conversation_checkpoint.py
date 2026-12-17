from dataclasses import dataclass

from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.conversation_turn_state_machine import (
    ConversationTurnStateMachine,
)
from pr_auto_reviewer.domain.value_objects.turn_parse_result import TurnParseResult


@dataclass(frozen=True)
class ConversationCheckpoint:
    messages: tuple[ConversationMessage, ...]
    guardrail_counters: tuple[tuple[str, int], ...]
    seen_tool_keys: tuple[str, ...]
    replayed_tool_keys: tuple[str, ...]
    current_turn_state: ConversationTurnStateMachine | None
    consecutive_blocks: int = 0
    verdict_nudged: bool = False
    coverage_autofill_attempted: bool = False
    run_snippet_count: int = 0
    repeated_tool_call_streak: int = 0
    last_verdict: TurnParseResult | None = None
