"""Execute and guard exploration-tool turns."""

from __future__ import annotations

import json
import time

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
from pr_auto_reviewer.application.services.review_telemetry import ReviewTelemetry
from pr_auto_reviewer.domain.exceptions.review_budget_exhausted_error import (
    ReviewBudgetExhaustedError,
)
from pr_auto_reviewer.domain.ports.logger_port import LoggerPort
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.conversation_prompt import ConversationPrompt
from pr_auto_reviewer.domain.value_objects.conversation_turn_state import (
    ConversationTurnState,
)
from pr_auto_reviewer.domain.value_objects.tool_call import ToolCall

_MAX_REPEATED_TOOL_CALLS = 3
_MAX_READ_FILE_REPLAYS = 2
_MIN_READ_FILE_REPLAY_FILES = 2


class ToolTurnHandler:
    """Apply replay limits, execute tools, and append serialized results."""

    def __init__(
        self,
        dependencies: AgentConversationDependencies,
        coverage_tracker: CoverageTracker,
    ) -> None:
        self._logger: LoggerPort = dependencies.logger
        self._prompt_renderer: ConversationPromptRendererPort = (
            dependencies.prompt_renderer
        )
        self._telemetry = ReviewTelemetry(dependencies.logger)

        self._coverage_tracker = coverage_tracker

    def process(
        self,
        state: ConversationLoopState,
        tool_call: ToolCall,
        context: ConversationContext,
    ) -> bool:
        """Process one tool call and return whether the loop should continue."""
        call_key = (
            tool_call.tool_name,
            json.dumps(tool_call.arguments, sort_keys=True, default=str),
        )
        changed_count = len(context.command.changed_files)
        if call_key in state.seen_tool_calls and not self.replay_allowed(
            state, call_key, tool_call, changed_count,
        ):
            return self._handle_repeated(state, call_key, tool_call, changed_count)
        if state.verdict_nudged:
            self._logger.warning(
                "Model continued exploring after the tool budget was exhausted"
            )
            return False
        state.turn_state = state.turn_state.transition(
            ConversationTurnState.TOOL_REQUESTED
        )
        return self._execute(state, tool_call, call_key, context)

    def replay_allowed(
        self,
        state: ConversationLoopState,
        call_key: tuple[str, str],
        tool_call: ToolCall,
        changed_file_count: int,
    ) -> bool:
        """Return whether a repeated read-file call may be replayed."""
        return (
            tool_call.tool_name == "read_file"
            and changed_file_count >= _MIN_READ_FILE_REPLAY_FILES
            and state.read_file_replays.get(call_key, 0) < _MAX_READ_FILE_REPLAYS
        )

    def _handle_repeated(
        self,
        state: ConversationLoopState,
        call_key: tuple[str, str],
        tool_call: ToolCall,
        changed_file_count: int,
    ) -> bool:
        """Refuse an unproductive repeated tool call or replay cached evidence."""
        cached = state.read_file_results.get(call_key)
        if (
            cached is not None
            and tool_call.tool_name == "read_file"
            and changed_file_count >= _MIN_READ_FILE_REPLAY_FILES
        ):
            state.repeated_tool_call_streak += 1
            if state.repeated_tool_call_streak >= _MAX_REPEATED_TOOL_CALLS:
                raise ReviewBudgetExhaustedError(
                    "Conversation made no progress after cached repeated tool calls"
                )
            state.messages.append(
                ConversationMessage(
                    role="user",
                    content=json.dumps({
                        "status": cached.status,
                        "data": cached.data,
                        "error": cached.error,
                    }),
                    tool_result=cached,
                )
            )
            return True
        state.repeated_tool_call_streak += 1
        self._logger.debug(
            f"Tool call repeated ({tool_call.tool_name}); refusing and reprompting"
        )
        if state.repeated_tool_call_streak >= _MAX_REPEATED_TOOL_CALLS:
            raise ReviewBudgetExhaustedError(
                "Conversation made no progress after repeated tool calls"
            )
        state.messages.append(
            self._prompt_renderer.render(ConversationPrompt.REPEATED_TOOL_CALL, {})
        )
        return True

    def _execute(
        self,
        state: ConversationLoopState,
        tool_call: ToolCall,
        call_key: tuple[str, str],
        context: ConversationContext,
    ) -> bool:
        """Execute a new tool call and update evidence counters."""
        state.repeated_tool_call_streak = 0
        if tool_call.tool_name == "read_file" and call_key in state.seen_tool_calls:
            state.read_file_replays[call_key] = (
                state.read_file_replays.get(call_key, 0) + 1
            )
        state.seen_tool_calls.add(call_key)
        started_at = time.perf_counter()
        result = None
        serialized = ""
        try:
            result = context.command.tool_execution.execute_tool(tool_call)
            state.turn_state = state.turn_state.transition(
                ConversationTurnState.TOOL_EXECUTED
            )
            if tool_call.tool_name == "read_file":
                state.read_file_results[call_key] = result
                state.coverage = self._coverage_tracker.record_read(
                    state.coverage,
                    result,
                    context.repo_path,
                    context.coverage.readable_changed_files,
                )
            elif tool_call.tool_name == "run_snippet":
                state.run_snippet_count += 1
            state.guardrails = state.guardrails.record_tool_call()
            serialized = json.dumps({
                "status": result.status,
                "data": result.data,
                "error": result.error,
            })
            state.messages.append(
                ConversationMessage(
                    role="user",
                    content=serialized,
                    tool_result=result,
                )
            )
            state.turn_state = state.turn_state.transition(
                ConversationTurnState.RESULT_DELIVERED
            )
            self._nudge(state)
        except Exception as exc:
            self._telemetry.record_tool_turn(
                review_session=context.command.review_session,
                phase_name=context.command.phase_name,
                phase_index=context.command.phase_index,
                turn=state.guardrails.turn,
                tool_name=tool_call.tool_name,
                serialized_tool_result_size=len(serialized),
                result=result,
                duration_seconds=time.perf_counter() - started_at,
                outcome=type(exc).__name__,
            )
            raise
        else:
            self._telemetry.record_tool_turn(
                review_session=context.command.review_session,
                phase_name=context.command.phase_name,
                phase_index=context.command.phase_index,
                turn=state.guardrails.turn,
                tool_name=tool_call.tool_name,
                serialized_tool_result_size=len(serialized),
                result=result,
                duration_seconds=time.perf_counter() - started_at,
            )
        return True

    def _nudge(self, state: ConversationLoopState) -> None:
        """Nudge the model once exploration may force a verdict."""
        if not state.guardrails.should_force_verdict() or state.verdict_nudged:
            return
        if (
            state.guardrails.turn < state.guardrails.min_turns
            and not self._coverage_tracker.complete(
                state.guardrails,
                state.coverage,
            )
        ):
            return
        state.verdict_nudged = True
        self._logger.debug("Tool budget reached; nudging verdict")
        state.messages.append(
            self._prompt_renderer.render(ConversationPrompt.FORCE_VERDICT, {})
        )
