"""Value object carrying one phase conversation request."""

from __future__ import annotations

from dataclasses import dataclass

from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.phase_sequence_checkpoint import (
    PhaseSequenceCheckpoint,
)
from pr_auto_reviewer.domain.value_objects.review_execution_control import (
    ReviewExecutionControl,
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
    phase_index: int = 0
    total_phases: int = 0
    continuation_messages: tuple[ConversationMessage, ...] = ()
    execution_control: ReviewExecutionControl | None = None
    sequence_checkpoint: PhaseSequenceCheckpoint | None = None
