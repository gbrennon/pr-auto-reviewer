"""Persisted state for a paused pull-request review."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ReviewCheckpoint:
    """Immutable checkpoint metadata and serialized conversation state."""

    checkpoint_id: str
    repository: str
    pr_number: int
    head_sha: str
    review_session: str
    review_start_time: float
    active_elapsed_seconds: float
    segment_start_time: float
    threshold_seconds: int
    next_resume_cycle: int
    phase_name: str = ""
    phase_index: int = 0
    current_turn: int = 0
    messages: tuple[tuple[str, str], ...] = ()
    counters: tuple[tuple[str, int], ...] = ()
    tool_evidence: tuple[tuple[str, str], ...] = ()
    aggregate_state: str = ""
    pending_terminal_result: tuple[tuple[str, str], ...] = ()
    claimed: bool = False
    claim_owner: str = ""
    turn_state: str = "awaiting_model_turn"
    completed_tool_cycles: int = 0
