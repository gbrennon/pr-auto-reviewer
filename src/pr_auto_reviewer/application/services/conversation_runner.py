"""Run the bounded agent conversation loop."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import replace
from pathlib import Path

from pr_auto_reviewer.application.dtos.agent_conversation_conversation_context import (
    ConversationContext,
)
from pr_auto_reviewer.application.dtos.agent_conversation_coverage_facts import (
    CoverageFacts,
)
from pr_auto_reviewer.application.dtos.agent_conversation_loop_state import (
    ConversationLoopState,
)
from pr_auto_reviewer.application.ports.outbound.conversation_prompt_renderer_port import (
    ConversationPromptRendererPort,
)
from pr_auto_reviewer.application.services.agent_conversation_coverage_tracker import (
    CoverageTracker,
)
from pr_auto_reviewer.application.services.agent_conversation_dependencies import (
    AgentConversationDependencies,
)
from pr_auto_reviewer.application.services.agent_conversation_transcript_recorder import (
    ConversationTranscriptRecorder,
)
from pr_auto_reviewer.application.services.conversation_turn_processor import (
    ConversationTurnProcessor,
)
from pr_auto_reviewer.application.services.review_timing_controller import (
    ReviewTimingController,
)
from pr_auto_reviewer.application.services.verdict_turn_handler import (
    VerdictTurnHandler,
)
from pr_auto_reviewer.domain.exceptions.max_turns_exceeded_error import (
    MaxTurnsExceededError,
)
from pr_auto_reviewer.domain.exceptions.review_pause_requested_error import (
    ReviewPauseRequestedError,
)
from pr_auto_reviewer.domain.messages.commands.run_agent_conversation_command import (
    RunAgentConversationCommand,
)
from pr_auto_reviewer.domain.value_objects.conversation_guardrails import (
    ConversationGuardrails,
)
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.conversation_prompt import ConversationPrompt
from pr_auto_reviewer.domain.value_objects.conversation_turn_state_machine import (
    ConversationTurnStateMachine,
)
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.phase_sequence_checkpoint import (
    PhaseSequenceCheckpoint,
)
from pr_auto_reviewer.domain.value_objects.review_checkpoint import ReviewCheckpoint
from pr_auto_reviewer.domain.value_objects.tool_result import ToolResult


class ConversationRunner:
    """Initialize state, run turns, and handle bounded exhaustion fallback."""

    def __init__(
        self,
        dependencies: AgentConversationDependencies,
        turn_processor: ConversationTurnProcessor,
        verdict_handler: VerdictTurnHandler,
        recorder: ConversationTranscriptRecorder,
        timing_controller: ReviewTimingController | None = None,
    ) -> None:
        self._dependencies = dependencies
        self._turn_processor = turn_processor
        self._verdict_handler = verdict_handler
        self._recorder = recorder
        self._timing_controller = timing_controller
        self._coverage_tracker = CoverageTracker()
        self._prompt_renderer: ConversationPromptRendererPort = (
            dependencies.prompt_renderer
        )

    def run(self, command: RunAgentConversationCommand) -> PhaseResult:
        """Run the conversation until a result or bounded exhaustion."""
        state, context = self._initial_state(command)
        checkpoint = (
            command.execution_control.checkpoint
            if command.execution_control is not None
            else None
        )
        if checkpoint is not None and checkpoint.pending_terminal_result is not None:
            return checkpoint.pending_terminal_result
        try:
            while state.guardrails.has_turns_remaining():
                should_continue, result = self._turn_processor.process(state, context)
                if result is not None:
                    terminal_result = replace(
                        result,
                        conversation_messages=tuple(state.messages),
                    )
                    self._raise_pause_if_needed(command, state, terminal_result)
                    return terminal_result
                self._raise_pause_if_needed(command, state)
                if not should_continue:
                    break
            return self._exhausted_result(state, context)
        except Exception as exc:
            exc.partial_metrics = (
                state.guardrails.turn,
                state.coverage.read_file_count,
                state.run_snippet_count,
            )
            raise

    def _raise_pause_if_needed(
        self,
        command: RunAgentConversationCommand,
        state: ConversationLoopState,
        terminal_result: PhaseResult | None = None,
    ) -> None:
        if self._timing_controller is None:
            return
        checkpoint = self._timing_controller.after_completed_turn(
            command,
            state,
            self._sequence_checkpoint(command, state),
        )
        if checkpoint is None:
            return
        if terminal_result is not None:
            checkpoint = replace(
                checkpoint,
                pending_terminal_result=terminal_result,
            )
        control = command.execution_control
        if control is None:
            raise RuntimeError("A pause checkpoint requires execution control")
        raise ReviewPauseRequestedError(
            checkpoint,
            self._timing_controller.pause_outcome(
                checkpoint,
                control.poll_interval_seconds,
                control.threshold_seconds,
            ),
        )

    def guardrails_for_files(
        self,
        repo_path: Path,
        changed_files: list[str],
    ) -> ConversationGuardrails:
        """Scale guardrails to readable changed files."""
        coverage = self._coverage_tracker.discover(repo_path, changed_files)
        return self._scaled_guardrails(coverage.readable_changed_files)

    @staticmethod
    def _sequence_checkpoint(
        command: RunAgentConversationCommand,
        state: ConversationLoopState,
    ) -> PhaseSequenceCheckpoint:
        snapshot = command.sequence_checkpoint
        return PhaseSequenceCheckpoint(
            phase_name=command.phase_name,
            phase_index=command.phase_index,
            completed_turn=state.guardrails.turn,
            completed_phase_results=(
                snapshot.completed_phase_results if snapshot is not None else ()
            ),
            completed_findings=(
                snapshot.completed_findings if snapshot is not None else ()
            ),
            next_phase_brief=(
                snapshot.next_phase_brief if snapshot is not None else None
            ),
            accumulated_praise=tuple(state.accumulated_praise),
            accumulated_suggestions=tuple(state.accumulated_suggestions),
        )

    def _initial_state(
        self,
        command: RunAgentConversationCommand,
    ) -> tuple[ConversationLoopState, ConversationContext]:
        """Build initial context, state, and rendered messages."""
        coverage = self._coverage_tracker.discover(
            command.repo_path,
            command.changed_files,
            command.coverage_files,
        )
        guardrails = self.guardrails_for_files(
            command.repo_path,
            list(coverage.readable_coverage_files),
        )
        context = ConversationContext(command, coverage, guardrails)
        checkpoint = (
            command.execution_control.checkpoint
            if command.execution_control is not None
            else None
        )
        if checkpoint is not None:
            return self._resumed_state(context, checkpoint)
        state = ConversationLoopState(
            messages=self._initial_messages(command, context),
            guardrails=context.initial_guardrails,
            coverage=context.coverage,
            seen_tool_calls=set(),
            read_file_results={},
            accumulated_praise=[],
            accumulated_suggestions=[],
            consecutive_blocks=0,
            verdict_nudged=False,
            coverage_autofill_attempted=False,
            run_snippet_count=0,
            repeated_tool_call_streak=0,
            read_file_replays={},
            last_verdict=None,
            turn_state=ConversationTurnStateMachine.initial(),
        )
        return state, context

    def _initial_messages(
        self,
        command: RunAgentConversationCommand,
        context: ConversationContext,
    ) -> list[ConversationMessage]:
        file_listing = "\n  - ".join(command.changed_files) or "(none)"
        messages = list(command.continuation_messages) or [
            ConversationMessage(role="system", content=command.system_prompt),
            self._prompt_renderer.render(
                ConversationPrompt.INITIAL_USER,
                {
                    "file_listing": file_listing,
                    "repo_path": command.repo_path,
                    "exploration_budget": (
                        context.initial_guardrails.exploration_budget_range()
                    ),
                },
            ),
        ]
        if command.continuation_messages:
            messages.append(
                ConversationMessage(role="user", content=command.system_prompt)
            )
        return messages

    def _resumed_state(
        self,
        context: ConversationContext,
        checkpoint: ReviewCheckpoint,
    ) -> tuple[ConversationLoopState, ConversationContext]:
        counters = dict(checkpoint.guardrail_counters)
        guardrails = replace(
            context.initial_guardrails,
            demands_issued=counters.get("demands_issued", 0),
            turn=counters.get("turn", checkpoint.completed_turn),
            consecutive_empty=counters.get("consecutive_empty", 0),
            consecutive_unparseable=counters.get("consecutive_unparseable", 0),
            tool_calls=counters.get("tool_calls", 0),
        )
        turn_state = (
            checkpoint.current_turn_state.current_turn_state
            if (
                checkpoint.current_turn_state is not None
                and checkpoint.current_turn_state.current_turn_state is not None
            )
            else ConversationTurnStateMachine.initial()
        )
        praise = [
            item for item in checkpoint.accumulated_praise if isinstance(item, dict)
        ]
        suggestions = [
            item
            for item in checkpoint.accumulated_suggestions
            if isinstance(item, dict)
        ]
        conversation = checkpoint.current_turn_state
        coverage, read_file_results = self._resume_evidence(
            context, checkpoint.conversation_messages
        )
        state = ConversationLoopState(
            messages=list(checkpoint.conversation_messages),
            guardrails=guardrails,
            coverage=coverage,
            seen_tool_calls=self._decode_tool_keys(checkpoint.seen_tool_keys),
            read_file_results=read_file_results,
            accumulated_praise=praise,
            accumulated_suggestions=suggestions,
            consecutive_blocks=(
                conversation.consecutive_blocks if conversation is not None else 0
            ),
            verdict_nudged=(
                conversation.verdict_nudged if conversation is not None else False
            ),
            coverage_autofill_attempted=(
                conversation.coverage_autofill_attempted
                if conversation is not None
                else False
            ),
            run_snippet_count=(
                conversation.run_snippet_count if conversation is not None else 0
            ),
            repeated_tool_call_streak=(
                conversation.repeated_tool_call_streak
                if conversation is not None
                else 0
            ),
            read_file_replays=self._decode_replay_keys(checkpoint.replayed_tool_keys),
            last_verdict=(
                conversation.last_verdict if conversation is not None else None
            ),
            turn_state=turn_state,
        )
        return state, context

    def _resume_evidence(
        self,
        context: ConversationContext,
        messages: tuple[ConversationMessage, ...],
    ) -> tuple[CoverageFacts, dict[tuple[str, str], ToolResult]]:
        coverage = context.coverage
        read_file_results: dict[tuple[str, str], ToolResult] = {}
        pending_call = None
        for message in messages:
            if message.tool_call is not None:
                pending_call = message.tool_call
            if message.tool_result is None or pending_call is None:
                continue
            call_key = (
                pending_call.tool_name,
                json.dumps(pending_call.arguments, sort_keys=True),
            )
            if pending_call.tool_name == "read_file":
                read_file_results[call_key] = message.tool_result
                coverage = self._coverage_tracker.record_read(
                    coverage,
                    message.tool_result,
                    context.repo_path,
                    context.coverage.readable_changed_files,
                )
            pending_call = None
        return coverage, read_file_results

    @staticmethod
    def _decode_tool_keys(
        keys: tuple[str, ...],
    ) -> set[tuple[str, str]]:
        return {
            (key.split(":", 1)[0], key.split(":", 1)[1]) for key in keys if ":" in key
        }

    @staticmethod
    def _decode_replay_keys(
        keys: tuple[str, ...],
    ) -> dict[tuple[str, str], int]:
        return {
            (key.split(":", 1)[0], key.split(":", 1)[1]): 1
            for key in keys
            if ":" in key
        }

    def _exhausted_result(
        self,
        state: ConversationLoopState,
        context: ConversationContext,
    ) -> PhaseResult:
        if not state.coverage_autofill_attempted:
            self._coverage_tracker.autofill(
                state,
                context,
                reserve_coverage=True,
            )
        forced_result = self._verdict_handler.attempt_final(state, context)
        if forced_result is not None:
            return replace(
                forced_result,
                conversation_messages=tuple(state.messages),
            )
        self._recorder.record(context, state, None)
        fd, dump_path = tempfile.mkstemp(
            prefix="pr-review-exhausted-",
            suffix=".json",
        )
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(
                [
                    {"role": message.role, "content": message.content}
                    for message in state.messages
                ],
                handle,
                indent=2,
                default=str,
            )
        raise MaxTurnsExceededError(
            f"Phase exceeded max turns ({state.guardrails.max_turns}) "
            f"without a verdict. Full conversation dumped to {dump_path}"
        )

    def _scaled_guardrails(
        self,
        readable_files: tuple[str, ...],
    ) -> ConversationGuardrails:
        """Return configured guardrails scaled to the readable file set."""
        base = self._dependencies.build_guardrails()
        return self._dependencies.guardrail_scaling.apply(
            base,
            readable_file_count=len(readable_files),
        )
