"""Value object carrying one phase conversation request."""

from __future__ import annotations

from dataclasses import dataclass

from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.review_phase import ReviewPhase

from .phase_sequence_state import PhaseSequenceState


@dataclass(frozen=True)
class PhaseRunRequest:
    """Inputs shared by phase dispatch and retry operations."""

    phase: ReviewPhase
    prompt: str
    state: PhaseSequenceState
    coverage: tuple[str, ...]
    existing_ids: frozenset[str]
    continuation_messages: tuple[ConversationMessage, ...] = ()
    continuation_turn: int | None = None
    continuation_tool_calls: int | None = None
    continuation_demands_issued: int | None = None
    continuation_read_file_paths: tuple[str, ...] = ()
    phase_index: int = 0
