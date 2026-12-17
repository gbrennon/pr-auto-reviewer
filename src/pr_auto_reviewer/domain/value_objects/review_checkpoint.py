from dataclasses import dataclass

from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.value_objects.conversation_checkpoint import (
    ConversationCheckpoint,
)
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.phase_sequence_checkpoint import (
    PhaseSequenceCheckpoint,
)


@dataclass(frozen=True)
class ReviewCheckpoint:
    schema_version: int
    repository: str
    pr_number: int
    head_sha: str
    review_session: str
    review_start_time: str
    active_elapsed_seconds: float
    current_attempt: int
    feedback_round: int
    phase_name: str
    phase_index: int
    completed_turn: int
    conversation_messages: tuple[ConversationMessage, ...]
    guardrail_counters: tuple[tuple[str, int], ...]
    seen_tool_keys: tuple[str, ...]
    replayed_tool_keys: tuple[str, ...]
    accumulated_praise: tuple[object, ...]
    accumulated_suggestions: tuple[object, ...]
    current_turn_state: ConversationCheckpoint | None
    completed_phase_results: tuple[PhaseSequenceCheckpoint, ...]
    completed_findings: tuple[ReviewFinding, ...]
    next_phase_brief: str | None
    next_resume_cycle: int
    checkpoint_id: str = ""
    claimed_by_pid: int | None = None
    pending_terminal_result: PhaseResult | None = None
