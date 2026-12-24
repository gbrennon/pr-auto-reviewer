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
from pr_auto_reviewer.application.dtos.agent_conversation_loop_state import (
    ConversationLoopState,
)
from pr_auto_reviewer.application.dtos.phase_result_payload_codec import (
    PhaseResultPayloadCodec,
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
from pr_auto_reviewer.application.services.verdict_turn_handler import (
    VerdictTurnHandler,
)
from pr_auto_reviewer.domain.exceptions.max_turns_exceeded_error import (
    MaxTurnsExceededError,
)
from pr_auto_reviewer.domain.exceptions.review_pause_requested_error import (
    ReviewPauseRequestedError,
)
from pr_auto_reviewer.domain.exceptions.review_verdict_error import ReviewVerdictError
from pr_auto_reviewer.domain.exceptions.unparseable_review_response_error import (
    UnparseableReviewResponseError,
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
from pr_auto_reviewer.domain.value_objects.conversation_turn_state import (
    ConversationTurnState,
)
from pr_auto_reviewer.domain.value_objects.conversation_turn_state_machine import (
    ConversationTurnStateMachine,
)
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.review_checkpoint_update import (
    ReviewCheckpointUpdate,
)


class ConversationRunner:
    """Initialize state, run turns, and handle bounded exhaustion fallback."""

    def __init__(
        self,
        dependencies: AgentConversationDependencies,
        turn_processor: ConversationTurnProcessor,
        verdict_handler: VerdictTurnHandler,
        recorder: ConversationTranscriptRecorder,
    ) -> None:
        self._dependencies = dependencies
        self._turn_processor = turn_processor
        self._verdict_handler = verdict_handler
        self._recorder = recorder
        self._coverage_tracker = CoverageTracker()
        self._prompt_renderer: ConversationPromptRendererPort = (
            dependencies.prompt_renderer
        )

    def run(self, command: RunAgentConversationCommand) -> PhaseResult:
        """Run the conversation until a result or bounded exhaustion."""
        self._dependencies.logger.info(
            f"LIFECYCLE event=conversation_started phase={command.phase_name or 'unknown'} "
            f"purpose={command.purpose} review_session={command.review_session}"
        )
        state, context = self._initial_state(command)
        pending = self._pending_terminal_result(command)
        if pending is not None:
            self._dependencies.logger.info(
                f"LIFECYCLE event=conversation_resumed phase={command.phase_name or 'unknown'} "
                f"turn={state.guardrails.turn}"
            )
            return replace(
                pending,
                conversation_messages=tuple(state.messages),
            )
        while state.guardrails.has_turns_remaining():
            try:
                should_continue, result = self._turn_processor.process(
                    state, context,
                )
            except UnparseableReviewResponseError:
                self._dependencies.logger.warning(
                    "review_turn_unparseable "
                    f"phase={command.phase_name or 'unknown'} "
                    f"turn={state.guardrails.turn} "
                    f"consecutive={state.guardrails.consecutive_unparseable}"
                )
                self._raise_pause_if_needed(command, state, None)
                raise
            if result is not None:
                self._raise_pause_if_needed(command, state, result)
                return replace(
                    result,
                    conversation_messages=tuple(state.messages),
                )
            self._raise_pause_if_needed(command, state, None)
            if not should_continue:
                break
        return self._exhausted_result(state, context)

    def guardrails_for_files(
        self,
        repo_path: Path,
        changed_files: list[str],
    ) -> ConversationGuardrails:
        """Scale guardrails to readable changed files."""
        coverage = self._coverage_tracker.discover(repo_path, changed_files)
        return self._scaled_guardrails(coverage.readable_changed_files)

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
        guardrails, coverage = self._restore_checkpoint_state(
            guardrails,
            coverage,
            command,
        )
        context = ConversationContext(command, coverage, guardrails)
        file_listing = "\n  - ".join(command.changed_files) or "(none)"
        checkpoint = command.execution_control.checkpoint if command.execution_control else None
        saved_messages = (
            tuple(
                ConversationMessage(role=role, content=content)
                for role, content in checkpoint.messages
            )
            if checkpoint is not None
            else ()
        )
        messages = list(command.continuation_messages or saved_messages) or [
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
        state = ConversationLoopState(
            messages=messages,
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
            turn_state=self._restored_turn_state(checkpoint),
        )
        return state, context

    def _exhausted_result(
        self,
        state: ConversationLoopState,
        context: ConversationContext,
    ) -> PhaseResult:
        if not state.coverage_autofill_attempted:
            self._coverage_tracker.autofill(
                state, context, reserve_coverage=True,
            )
        forced_result = self._verdict_handler.attempt_final(
            state,
            context,
            on_completed_turn=lambda result: self._raise_pause_if_needed(
                context.command,
                state,
                result,
            ),
        )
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
            f"without a verdict. Full conversation dumped to {dump_path}",
            conversation_messages=tuple(state.messages),
            turn=state.guardrails.turn,
            tool_calls=state.guardrails.tool_calls,
            demands_issued=state.guardrails.demands_issued,
            read_file_paths=tuple(sorted(state.coverage.read_file_paths)),
        )

    def _restore_checkpoint_state(
        self,
        guardrails: ConversationGuardrails,
        coverage,
        command: RunAgentConversationCommand,
    ) -> tuple[ConversationGuardrails, object]:
        """Restore persisted counters and inspected-file evidence."""
        checkpoint = command.execution_control.checkpoint if command.execution_control else None
        if checkpoint is not None:
            counters = dict(checkpoint.counters)
            paths = frozenset(
                value
                for kind, value in checkpoint.tool_evidence
                if kind == "read_file"
            )
            guardrails = replace(
                guardrails,
                tool_calls=counters.get("tool_calls", guardrails.tool_calls),
                demands_issued=counters.get(
                    "demands_issued",
                    guardrails.demands_issued,
                ),
                turn=counters.get("turn", guardrails.turn),
            )
            coverage = replace(
                coverage,
                read_file_paths=paths,
                read_file_count=len(paths),
            )
        if command.continuation_turn is not None:
            guardrails = replace(
                guardrails,
                tool_calls=(
                    command.continuation_tool_calls
                    if command.continuation_tool_calls is not None
                    else guardrails.tool_calls
                ),
                demands_issued=(
                    command.continuation_demands_issued
                    if command.continuation_demands_issued is not None
                    else guardrails.demands_issued
                ),
                turn=command.continuation_turn,
            )
            continuation_paths = frozenset(command.continuation_read_file_paths)
            coverage = replace(
                coverage,
                read_file_paths=continuation_paths,
                read_file_count=len(continuation_paths),
            )
        return guardrails, coverage

    def _raise_pause_if_needed(
        self,
        command: RunAgentConversationCommand,
        state: ConversationLoopState,
        terminal_result: PhaseResult | None,
    ) -> None:
        """Checkpoint the latest turn before issuing another fallback request."""
        control = command.execution_control
        timing = self._dependencies.timing_controller
        coordinator = self._dependencies.execution_control_service
        if control is None or timing is None or coordinator is None:
            return
        if not timing.after_completed_turn(control):
            return
        update = ReviewCheckpointUpdate(
            phase_name=command.phase_name,
            phase_index=command.phase_index,
            current_turn=(
                terminal_result.turn_count
                if terminal_result is not None
                else state.guardrails.turn
            ),
            messages=tuple(
                (message.role, message.content) for message in state.messages
            ),
            tool_evidence=tuple(
                ("read_file", path)
                for path in sorted(state.coverage.read_file_paths)
            ),
            aggregate_state=command.aggregate_state,
            counters=(
                ("tool_calls", state.guardrails.tool_calls),
                ("demands_issued", state.guardrails.demands_issued),
                ("turn", state.guardrails.turn),
                ("review_conversations", command.review_conversations),
            ),
            pending_terminal_result=(
                (
                    (
                        "payload",
                        json.dumps(
                            PhaseResultPayloadCodec.to_payload(terminal_result),
                            sort_keys=True,
                        ),
                    ),
                )
                if terminal_result is not None
                else ()
            ),
            turn_state=state.turn_state.current.value,
            completed_tool_cycles=state.turn_state.completed_tool_cycles,
        )
        updated_control = coordinator.checkpoint(control, update)
        raise ReviewPauseRequestedError(
            "Review active-duration boundary crossed; checkpoint retained.",
            updated_control,
            phase_name=command.phase_name,
            completed_turn=update.current_turn,
        )

    @staticmethod
    def _pending_terminal_result(
        command: RunAgentConversationCommand,
    ) -> PhaseResult | None:
        checkpoint = (
            command.execution_control.checkpoint
            if command.execution_control is not None
            else None
        )
        if checkpoint is None or not checkpoint.pending_terminal_result:
            return None
        raw_pending = checkpoint.pending_terminal_result
        normalized_pending: tuple[tuple[str, str], ...]
        if len(raw_pending) == 2 and all(
            isinstance(value, str) for value in raw_pending
        ):
            normalized_pending = (("payload", raw_pending[1]),)
        elif len(raw_pending) == 2 and all(
            isinstance(value, tuple) for value in raw_pending
        ):
            normalized_pending = (
                ("".join(raw_pending[0]), "".join(raw_pending[1])),
            )
        else:
            normalized_pending = raw_pending
        payload = dict(normalized_pending).get("payload")
        if not isinstance(payload, str):
            raise ReviewVerdictError(
                "Review checkpoint pending terminal result is invalid."
            )
        try:
            decoded = json.loads(payload)
            if not isinstance(decoded, dict):
                raise TypeError("pending result is not an object")
            result = PhaseResultPayloadCodec.from_payload(decoded)
        except (TypeError, ValueError, json.JSONDecodeError) as error:
            raise ReviewVerdictError(
                "Review checkpoint pending terminal result is invalid."
            ) from error
        if result is None or result.llm_verdict is None:
            raise ReviewVerdictError(
                "Review checkpoint pending terminal result is invalid."
            )
        return result

    def _restored_turn_state(self, checkpoint) -> ConversationTurnStateMachine:
        """Restore protocol state required for the next model turn."""
        if checkpoint is None:
            return ConversationTurnStateMachine.initial()
        try:
            current = ConversationTurnState(checkpoint.turn_state)
        except ValueError:
            current = ConversationTurnState.AWAITING_MODEL_TURN
        cycles = checkpoint.completed_tool_cycles
        if (
            current is ConversationTurnState.AWAITING_MODEL_TURN
            and cycles == 0
            and checkpoint.tool_evidence
        ):
            current = ConversationTurnState.RESULT_DELIVERED
            cycles = 1
        return ConversationTurnStateMachine(current, cycles)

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

