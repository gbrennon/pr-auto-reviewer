"""Pause review execution at completed model and tool turns."""

from __future__ import annotations

from datetime import UTC, datetime

from pr_auto_reviewer.application.dtos.agent_conversation_loop_state import (
    ConversationLoopState,
)
from pr_auto_reviewer.application.ports.outbound.clock_port import ClockPort
from pr_auto_reviewer.domain.messages.commands.run_agent_conversation_command import (
    RunAgentConversationCommand,
)
from pr_auto_reviewer.domain.value_objects.conversation_checkpoint import (
    ConversationCheckpoint,
)
from pr_auto_reviewer.domain.value_objects.phase_sequence_checkpoint import (
    PhaseSequenceCheckpoint,
)
from pr_auto_reviewer.domain.value_objects.review_checkpoint import ReviewCheckpoint
from pr_auto_reviewer.domain.value_objects.review_execution_control import (
    ReviewExecutionControl,
)
from pr_auto_reviewer.domain.value_objects.review_pause_outcome import (
    ReviewPauseOutcome,
)
from pr_auto_reviewer.domain.value_objects.review_time_policy import ReviewTimePolicy


class ReviewTimingController:
    """Build resumable checkpoints after safe completed-turn boundaries."""

    def __init__(self, clock: ClockPort) -> None:
        self._clock = clock

    def after_completed_turn(
        self,
        command: RunAgentConversationCommand,
        state: ConversationLoopState,
        sequence_checkpoint: PhaseSequenceCheckpoint,
    ) -> ReviewCheckpoint | None:
        """Return a checkpoint only when completed-turn timing requires pause."""
        control = command.execution_control
        if control is None:
            return None
        segment_elapsed_seconds = self._elapsed_seconds(control)
        decision = ReviewTimePolicy.from_poll_interval(
            control.poll_interval_seconds
        ).decide(
            segment_elapsed_seconds,
            turn_completed=True,
            current_cycle=control.current_cycle,
        )
        if not decision.should_pause:
            return None
        conversation = self._conversation_checkpoint(state)
        cumulative_elapsed_seconds = (
            control.prior_active_elapsed_seconds + segment_elapsed_seconds
        )
        return self._build_checkpoint(
            command,
            state,
            sequence_checkpoint,
            conversation,
            (
                cumulative_elapsed_seconds,
                decision.next_resume_cycle or control.current_cycle + 1,
            ),
        )

    def pause_outcome(
        self,
        checkpoint: ReviewCheckpoint,
        poll_interval_seconds: int,
        threshold_seconds: int,
    ) -> ReviewPauseOutcome:
        """Build the public pause outcome for a checkpoint."""
        return ReviewPauseOutcome(
            repository=checkpoint.repository,
            pr_number=checkpoint.pr_number,
            head_sha=checkpoint.head_sha,
            review_start_time=checkpoint.review_start_time,
            elapsed_seconds=checkpoint.active_elapsed_seconds,
            poll_interval_seconds=poll_interval_seconds,
            threshold_seconds=threshold_seconds,
            pause_reason="review_threshold_exceeded",
            phase_name=checkpoint.phase_name,
            phase_index=checkpoint.phase_index,
            completed_turn=checkpoint.completed_turn,
            checkpoint_id=checkpoint.checkpoint_id,
            checkpoint_state="saved",
            next_resume_cycle=checkpoint.next_resume_cycle,
        )

    @staticmethod
    def _build_checkpoint(
        command: RunAgentConversationCommand,
        state: ConversationLoopState,
        sequence_checkpoint: PhaseSequenceCheckpoint,
        conversation: ConversationCheckpoint,
        timing: tuple[float, int],
    ) -> ReviewCheckpoint:
        control = command.execution_control
        if control is None:
            raise ValueError("Execution control is required for a checkpoint")
        elapsed_seconds, next_resume_cycle = timing
        return ReviewCheckpoint(
            schema_version=1,
            repository=control.repository,
            pr_number=control.pr_number,
            head_sha=control.head_sha,
            review_session=command.review_session,
            review_start_time=control.review_start_time,
            active_elapsed_seconds=elapsed_seconds,
            current_attempt=0,
            feedback_round=0,
            phase_name=sequence_checkpoint.phase_name,
            phase_index=sequence_checkpoint.phase_index,
            completed_turn=sequence_checkpoint.completed_turn,
            conversation_messages=conversation.messages,
            guardrail_counters=conversation.guardrail_counters,
            seen_tool_keys=conversation.seen_tool_keys,
            replayed_tool_keys=conversation.replayed_tool_keys,
            accumulated_praise=tuple(state.accumulated_praise),
            accumulated_suggestions=tuple(state.accumulated_suggestions),
            current_turn_state=conversation,
            completed_phase_results=(sequence_checkpoint,),
            completed_findings=sequence_checkpoint.completed_findings,
            next_phase_brief=sequence_checkpoint.next_phase_brief,
            next_resume_cycle=next_resume_cycle,
            checkpoint_id=(
                f"{control.repository}:{control.pr_number}:{control.head_sha}:"
                f"{sequence_checkpoint.phase_index}:{sequence_checkpoint.completed_turn}"
            ),
            claimed_by_pid=None,
        )

    def _conversation_checkpoint(
        self, state: ConversationLoopState
    ) -> ConversationCheckpoint:
        return ConversationCheckpoint(
            messages=tuple(state.messages),
            guardrail_counters=self._guardrail_counters(state),
            seen_tool_keys=tuple(sorted(self._tool_keys(state))),
            replayed_tool_keys=tuple(sorted(self._replayed_tool_keys(state))),
            current_turn_state=state.turn_state,
            consecutive_blocks=state.consecutive_blocks,
            verdict_nudged=state.verdict_nudged,
            coverage_autofill_attempted=state.coverage_autofill_attempted,
            run_snippet_count=state.run_snippet_count,
            repeated_tool_call_streak=state.repeated_tool_call_streak,
            last_verdict=state.last_verdict,
        )

    def _elapsed_seconds(self, control: ReviewExecutionControl) -> float:
        anchor = control.segment_start_time or control.review_start_time
        start = datetime.fromisoformat(anchor)
        if start.tzinfo is None:
            start = start.replace(tzinfo=UTC)
        current = self._clock.now()
        if current.tzinfo is None:
            current = current.replace(tzinfo=UTC)
        return max(0.0, (current - start).total_seconds())

    @staticmethod
    def _guardrail_counters(
        state: ConversationLoopState,
    ) -> tuple[tuple[str, int], ...]:
        guardrails = state.guardrails
        return (
            ("demands_issued", guardrails.demands_issued),
            ("turn", guardrails.turn),
            ("consecutive_empty", guardrails.consecutive_empty),
            ("consecutive_unparseable", guardrails.consecutive_unparseable),
            ("tool_calls", guardrails.tool_calls),
        )

    @staticmethod
    def _tool_keys(state: ConversationLoopState) -> tuple[str, ...]:
        return tuple(f"{name}:{arguments}" for name, arguments in state.seen_tool_calls)

    @staticmethod
    def _replayed_tool_keys(state: ConversationLoopState) -> tuple[str, ...]:
        return tuple(
            f"{name}:{arguments}" for name, arguments in state.read_file_replays
        )
