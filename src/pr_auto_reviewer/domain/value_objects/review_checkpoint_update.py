"""Latest conversation state written to a review checkpoint."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ReviewCheckpointUpdate:
    """Conversation metadata captured when a review pauses."""

    phase_name: str
    phase_index: int
    current_turn: int
    messages: tuple[tuple[str, str], ...]
    counters: tuple[tuple[str, int], ...] = ()
    tool_evidence: tuple[tuple[str, str], ...] = ()
    aggregate_state: str = ""
    pending_terminal_result: tuple[tuple[str, str], ...] = ()
    turn_state: str = "awaiting_model_turn"
    completed_tool_cycles: int = 0
