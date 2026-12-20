"""RunAgentConversationCommand — input for running a single-phase agent conversation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ...value_objects.conversation_message import ConversationMessage
from ...value_objects.conversation_purpose import ConversationPurpose
from ...value_objects.review_execution_control import ReviewExecutionControl


@dataclass(frozen=True)
class RunAgentConversationCommand:
    """Command to run a single-phase multi-turn agent conversation.

    Carries the system prompt, repository path, changed files, the
    tool executor for repository exploration, and the phase name
    for conversation logging.
    """

    system_prompt: str
    repo_path: Path
    changed_files: list[str]
    tool_execution: Any
    review_session: str
    """Opaque review-run key (start timestamp) grouping transcripts for one run."""
    model: str = ""
    phase_name: str = ""
    phase_index: int = 0
    total_phases: int = 0
    aggregate_state: str = ""
    review_conversations: int = 0
    subagent_role: str = ""
    purpose: ConversationPurpose = ConversationPurpose.REVIEWER_PHASE
    existing_item_ids: frozenset[str] = frozenset()
    coverage_files: tuple[str, ...] | None = None
    """Files that must be read before this phase may accept a verdict."""
    continuation_messages: tuple[ConversationMessage, ...] = ()
    """Prior messages to continue after manager/advisor intervention."""
    continuation_turn: int | None = None
    continuation_tool_calls: int | None = None
    continuation_demands_issued: int | None = None
    continuation_read_file_paths: tuple[str, ...] = ()
    execution_control: ReviewExecutionControl | None = None
