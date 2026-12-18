"""Build immutable phase-result evidence from conversation state."""

from __future__ import annotations

from pr_auto_reviewer.application.dtos.agent_conversation_conversation_context import (
    ConversationContext,
)
from pr_auto_reviewer.application.dtos.agent_conversation_loop_state import (
    ConversationLoopState,
)
from pr_auto_reviewer.application.dtos.agent_conversation_phase_result_evidence import (
    PhaseResultEvidence,
)


class ConversationEvidenceBuilder:
    """Translate mutable loop state into builder-ready evidence."""

    def build(
        self,
        state: ConversationLoopState,
        context: ConversationContext,
    ) -> PhaseResultEvidence:
        """Return immutable file, turn, and metadata evidence."""
        unread = tuple(
            sorted(
                set(context.coverage.readable_coverage_files)
                - state.coverage.read_file_paths
            )
        )
        tool_actions = tuple(
            message.tool_call.tool_name
            for message in state.messages
            if message.tool_call is not None
        )[: max(0, state.guardrails.max_tool_calls)]
        return PhaseResultEvidence(
            repo_path=context.repo_path,
            changed_files=context.changed_files,
            turn_count=state.guardrails.turn,
            read_file_calls=state.coverage.read_file_count,
            read_file_paths=tuple(sorted(state.coverage.read_file_paths)),
            run_snippet_calls=state.run_snippet_count,
            tool_actions=tool_actions,
            unread_changed_files=unread,
            accumulated_praise=tuple(state.accumulated_praise),
            accumulated_suggestions=tuple(state.accumulated_suggestions),
        )
