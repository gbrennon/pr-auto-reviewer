"""Validate verdict turns and build completed phase results."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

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
from pr_auto_reviewer.application.services.agent_conversation_evidence_builder import (
    ConversationEvidenceBuilder,
)
from pr_auto_reviewer.application.services.agent_conversation_transcript_recorder import (
    ConversationTranscriptRecorder,
)
from pr_auto_reviewer.application.services.conversation_budget_session import (
    ConversationBudgetSession,
)
from pr_auto_reviewer.application.services.phase_result_builder import (
    PhaseResultBuilder,
)
from pr_auto_reviewer.domain.exceptions.llm_unavailable_error import LlmUnavailableError
from pr_auto_reviewer.domain.exceptions.max_turns_exceeded_error import (
    MaxTurnsExceededError,
)
from pr_auto_reviewer.domain.exceptions.review_verdict_error import ReviewVerdictError
from pr_auto_reviewer.domain.messages.commands.parse_review_turn_command import (
    ParseReviewTurnCommand,
)
from pr_auto_reviewer.domain.messages.events.conversation_completed_event import (
    ConversationCompletedEvent,
)
from pr_auto_reviewer.domain.ports.logger_port import LoggerPort
from pr_auto_reviewer.domain.value_objects.conversation_decision import (
    ConversationDecision,
)
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.conversation_prompt import ConversationPrompt
from pr_auto_reviewer.domain.value_objects.conversation_purpose import (
    ConversationPurpose,
)
from pr_auto_reviewer.domain.value_objects.conversation_turn_state import (
    ConversationTurnState,
)
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.turn_kind import TurnKind
from pr_auto_reviewer.domain.value_objects.turn_parse_result import TurnParseResult


class VerdictTurnHandler:
    """Enforce coverage, collect metadata, and accept validated verdicts."""

    def __init__(
        self,
        dependencies: AgentConversationDependencies,
        coverage_tracker: CoverageTracker,
        result_builder: PhaseResultBuilder,
        recorder: ConversationTranscriptRecorder,
    ) -> None:
        self._dependencies = dependencies
        self._logger: LoggerPort = dependencies.logger
        self._coverage_tracker = coverage_tracker
        self._result_builder = result_builder
        self._recorder = recorder
        self._evidence_builder = ConversationEvidenceBuilder()
        self._prompt_renderer: ConversationPromptRendererPort = (
            dependencies.prompt_renderer
        )

    def process(
        self,
        state: ConversationLoopState,
        parsed: TurnParseResult,
        context: ConversationContext,
    ) -> tuple[bool, PhaseResult | None]:
        """Accept a verdict or demand bounded additional exploration."""
        coverage_complete = self._coverage_tracker.complete(
            state.guardrails,
            state.coverage,
        )
        verdict = (parsed.metadata or {}).get("verdict", "").lower()
        partial_review_is_conclusive = (
            verdict == "changes_requested"
            and state.guardrails.tool_calls > 0
        )
        if state.verdict_nudged and not coverage_complete and not partial_review_is_conclusive:
            self._logger.warning("Final verdict omitted required changed-file coverage")
            return False, None
        decision, state.guardrails = state.guardrails.judge_verdict(
            exploration_complete=coverage_complete or partial_review_is_conclusive,
        )
        if decision is ConversationDecision.ACCEPT_VERDICT:
            state.turn_state = state.turn_state.transition(
                ConversationTurnState.COMPLETED
            )
            if context.command.purpose is ConversationPurpose.ARCHITECT_PHASE:
                self.collect_optional_metadata(state, context)
            return False, self.finish_final(parsed, state, context)
        if decision is ConversationDecision.REFUSED_EXPLORATION:
            raise MaxTurnsExceededError(
                "Model refused exploration after "
                f"{state.guardrails.demands_issued} demand(s)"
            )
        state.turn_state = state.turn_state.transition(
            ConversationTurnState.REPROMPTING
        )
        self._request_coverage(state, context)
        return True, None

    def collect_optional_metadata(
        self,
        state: ConversationLoopState,
        context: ConversationContext,
    ) -> None:
        """Collect optional praise and suggestions after a verdict."""
        parsed = self._optional_metadata_turn(state, context)
        if parsed is None:
            return
        metadata = parsed.metadata or {}
        state.accumulated_praise = self._result_builder.merge_items(
            state.accumulated_praise,
            metadata.get("praise"),
        )
        state.accumulated_suggestions = self._result_builder.merge_items(
            state.accumulated_suggestions,
            metadata.get("suggestions"),
        )

    def attempt_final(
        self,
        state: ConversationLoopState,
        context: ConversationContext,
        on_completed_turn: Callable[[PhaseResult | None], None] | None = None,
    ) -> PhaseResult | None:
        """Request a tool-free verdict after turn exhaustion."""
        if state.guardrails.tool_calls <= 0:
            return None
        final_content, final_parsed = self.request_final(
            state,
            context,
            on_completed_turn=on_completed_turn,
        )
        if final_content is None or final_parsed is None:
            if state.last_verdict is None:
                return None
            return self._finish_attempt(
                "Recovered the last validated verdict after final prompt exhaustion.",
                state.last_verdict,
                state,
                context,
            )
        return self._finish_attempt(final_content, final_parsed, state, context)

    def request_final(
        self,
        state: ConversationLoopState,
        context: ConversationContext,
        on_completed_turn: Callable[[PhaseResult | None], None] | None = None,
    ) -> tuple[str | None, TurnParseResult | None]:
        """Send up to two verdict-only prompts and parse the first verdict."""
        original_system = state.messages[0].content if state.messages else ""
        final_system = ConversationMessage(
            role="system",
            content=(
                f"{original_system}\n\nFinal verdict mode: do not call tools "
                "or describe tool calls. Respond only with the final review JSON object."
            ),
        )
        prompts = (
            (
                "The review turn budget is exhausted. You inspected these files: "
                f"{', '.join(sorted(state.coverage.read_file_paths))}. Do not call tools. "
                "Respond with only final review JSON. Use changes_requested only for "
                "grounded items from inspected files. Use approved only when coverage "
                "is complete and no issues remain. Do not use commented."
            ),
            (
                "The previous response was not a verdict. Return exactly one JSON object "
                "with verdict, reason, summary, items, suggestions, and praise. Do not call tools."
            ),
        )
        command = context.command
        for prompt in prompts:
            request_messages = [
                final_system,
                *state.messages[1:2],
                ConversationMessage(role="user", content=prompt),
            ]
            state.messages.append(request_messages[-1])
            raw_result = self._final_attempt(request_messages, command)
            if len(raw_result) == 3:
                result = raw_result[:2]
                responded = bool(raw_result[2])
            else:
                result = raw_result
                responded = result[0] is not None
            candidate = self._candidate_result(result, state, context)
            if responded and on_completed_turn is not None:
                on_completed_turn(candidate)
            if result[0] is not None and result[1] is not None:
                return result
        return None, None

    def finish_final(
        self,
        parsed: TurnParseResult,
        state: ConversationLoopState,
        context: ConversationContext,
    ) -> PhaseResult:
        """Build and publish a validated final phase result."""
        if parsed.metadata:
            state.accumulated_praise = self._result_builder.merge_items(
                state.accumulated_praise,
                parsed.metadata.get("praise"),
            )
            state.accumulated_suggestions = self._result_builder.merge_items(
                state.accumulated_suggestions,
                parsed.metadata.get("suggestions"),
            )
        result = self._result_builder.build(
            parsed,
            self._evidence_builder.build(state, context),
            context.command.existing_item_ids,
        )
        self._recorder.record(context, state, result)
        self._recorder.publish(ConversationCompletedEvent(phase_result=result))
        return result

    def _request_coverage(
        self,
        state: ConversationLoopState,
        context: ConversationContext,
    ) -> None:
        """Autofill missing reads, then demand coverage from the model."""
        missing = sorted(
            set(context.coverage.readable_coverage_files)
            - state.coverage.read_file_paths
        )
        if missing and not state.coverage_autofill_attempted:
            state.coverage_autofill_attempted = True
            self._coverage_tracker.autofill(state, context)
            missing = sorted(
                set(context.coverage.readable_coverage_files)
                - state.coverage.read_file_paths
            )
            if missing and state.guardrails.tool_calls >= state.guardrails.max_tool_calls:
                state.verdict_nudged = True
                state.messages.append(
                    self._prompt_renderer.render(ConversationPrompt.FORCE_VERDICT, {})
                )
                return
        demand = self._prompt_renderer.render(ConversationPrompt.EXPLORE_BEFORE_VERDICT, {})
        state.messages.append(
            ConversationMessage(
                role="user",
                content=demand.content + self._coverage_tracker.demand(missing),
            )
        )

    def _optional_metadata_turn(
        self,
        state: ConversationLoopState,
        context: ConversationContext,
    ) -> TurnParseResult | None:
        """Run and parse the optional metadata turn."""
        if not state.guardrails.has_turns_remaining():
            return None
        state.messages.append(
            self._prompt_renderer.render(ConversationPrompt.SUGGESTIONS_PRAISE, {})
        )
        state.guardrails = state.guardrails.advance_turn()
        return self._optional_response(state, context)

    def _finish_attempt(
        self,
        content: str,
        parsed: TurnParseResult,
        state: ConversationLoopState,
        context: ConversationContext,
    ) -> PhaseResult | None:
        """Validate coverage and finish a final verdict attempt."""
        complete = self._coverage_tracker.complete(state.guardrails, state.coverage)
        approved = (parsed.metadata or {}).get("verdict") == "approved"
        if approved and not complete:
            self._logger.warning("Converting approval to changes requested after incomplete coverage")
            metadata = dict(parsed.metadata or {})
            metadata["verdict"] = "changes_requested"
            metadata["reason"] = (
                "The review identified no confirmed defect in the inspected files, "
                "but changed-file coverage was incomplete."
            )
            metadata["summary"] = (
                "Review publication is blocked pending inspection of all readable changed files."
            )
            parsed = replace(parsed, metadata=metadata, raw_items=[])
        state.turn_state = state.turn_state.transition(
            ConversationTurnState.COMPLETED
        )
        if not state.messages or state.messages[-1].content != content:
            state.messages.append(ConversationMessage(role="assistant", content=content))
        try:
            return self.finish_final(parsed, state, context)
        except ReviewVerdictError as error:
            self._logger.debug(f"Final verdict validation failed: {error}")
            return None

    def _candidate_result(
        self,
        result: tuple[str | None, TurnParseResult | None],
        state: ConversationLoopState,
        context: ConversationContext,
    ) -> PhaseResult | None:
        """Build a parsed final result without publishing it."""
        content, parsed = result
        if content is None:
            return None
        if not state.messages or state.messages[-1].content != content:
            state.messages.append(ConversationMessage(role="assistant", content=content))
        if parsed is None:
            return None
        try:
            return self._result_builder.build(
                parsed,
                self._evidence_builder.build(state, context),
                context.command.existing_item_ids,
            )
        except ReviewVerdictError as error:
            self._logger.debug(f"Final candidate validation failed: {error}")
            return None

    def _final_attempt(
        self,
        messages: list[ConversationMessage],
        command: Any,
    ) -> tuple[str | None, TurnParseResult | None, bool]:
        """Send one verdict-only request and parse its response."""
        session_id = ConversationBudgetSession.for_phase(
            command.review_session, command.phase_name, command.subagent_role,
        )
        try:
            content = self._dependencies.chat_port.send(
                messages,
                purpose=command.purpose,
                session_id=session_id,
            )
        except (StopIteration, LlmUnavailableError) as error:
            self._logger.debug(f"Final verdict attempt failed: {error}")
            return None, None, False
        if not content:
            return None, None, False
        parsed = self._dependencies.command_bus.dispatch(
            ParseReviewTurnCommand(content=content)
        )
        if getattr(parsed, "kind", None) is TurnKind.VERDICT:
            return content, parsed, True
        self._logger.debug("Final verdict response was not a verdict")
        return content, None, True

    def _optional_response(
        self,
        state: ConversationLoopState,
        context: ConversationContext,
    ) -> TurnParseResult | None:
        """Send and parse the optional metadata request."""
        command = context.command
        session_id = ConversationBudgetSession.for_phase(
            command.review_session, command.phase_name, command.subagent_role,
        )
        try:
            content = self._dependencies.chat_port.send(
                state.messages,
                purpose=command.purpose,
                session_id=session_id,
            )
        except (StopIteration, LlmUnavailableError) as error:
            self._logger.debug(f"Suggestions/praise turn skipped: {error}")
            return None
        if not content:
            return None
        state.messages.append(ConversationMessage(role="assistant", content=content))
        parsed = self._dependencies.command_bus.dispatch(
            ParseReviewTurnCommand(content=content)
        )
        if not getattr(parsed, "metadata", None):
            return None
        return parsed
