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
        state, context = self._initial_state(command)
        while state.guardrails.has_turns_remaining():
            should_continue, result = self._turn_processor.process(state, context)
            if result is not None:
                return replace(
                    result,
                    conversation_messages=tuple(state.messages),
                )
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
        context = ConversationContext(command, coverage, guardrails)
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
            turn_state=ConversationTurnStateMachine.initial(),
        )
        return state, context

    def _exhausted_result(
        self,
        state: ConversationLoopState,
        context: ConversationContext,
    ) -> PhaseResult:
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
                    self._serialize_message(message)
                    for message in state.messages
                ],
                handle,
                indent=2,
                default=str,
            )
        raise MaxTurnsExceededError(
            f"Phase exceeded max turns ({state.guardrails.max_turns}) "
            f"without a verdict. Full conversation dumped to {dump_path}",
            checkpoint=self._checkpoint(state),
        )

    def _serialize_message(self, message: ConversationMessage) -> dict[str, object]:
        """Serialize conversation content and tool metadata for exhaustion analysis."""
        return {
            "role": message.role,
            "content": message.content,
            "tool_call": (
                None
                if message.tool_call is None
                else {
                    "tool_name": message.tool_call.tool_name,
                    "arguments": message.tool_call.arguments,
                }
            ),
            "tool_result": (
                None
                if message.tool_result is None
                else {
                    "status": message.tool_result.status,
                    "data": message.tool_result.data,
                    "error": message.tool_result.error,
                }
            ),
        }

    def _checkpoint(self, state: ConversationLoopState) -> PhaseResult:
        """Capture resumable conversation evidence at exhaustion."""
        return PhaseResult(
            llm_suggestions=list(state.accumulated_suggestions),
            llm_praise=list(state.accumulated_praise),
            turn_count=state.guardrails.turn,
            read_file_calls=state.coverage.read_file_count,
            read_file_paths=tuple(sorted(state.coverage.read_file_paths)),
            run_snippet_calls=state.run_snippet_count,
            conversation_messages=tuple(state.messages),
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

