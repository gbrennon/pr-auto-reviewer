"""Process one model response in the agent conversation loop."""

from __future__ import annotations

import time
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
from pr_auto_reviewer.application.services.agent_conversation_dependencies import (
    AgentConversationDependencies,
)
from pr_auto_reviewer.application.services.agent_conversation_tool_turn_handler import (
    ToolTurnHandler,
)
from pr_auto_reviewer.application.services.agent_conversation_transcript_recorder import (
    ConversationTranscriptRecorder,
)
from pr_auto_reviewer.application.services.conversation_budget_session import (
    ConversationBudgetSession,
)
from pr_auto_reviewer.application.services.pr_identifier_service import (
    PRIdentifierService,
)
from pr_auto_reviewer.application.services.review_telemetry import ReviewTelemetry
from pr_auto_reviewer.application.services.turn_metadata_recorder import (
    TurnMetadataRecorder,
)
from pr_auto_reviewer.application.services.verdict_turn_handler import (
    VerdictTurnHandler,
)
from pr_auto_reviewer.domain.exceptions.advisor_blocked_error import AdvisorBlockedError
from pr_auto_reviewer.domain.exceptions.llm_unavailable_error import LlmUnavailableError
from pr_auto_reviewer.domain.exceptions.unparseable_review_response_error import (
    UnparseableReviewResponseError,
)
from pr_auto_reviewer.domain.messages.commands.parse_review_turn_command import (
    ParseReviewTurnCommand,
)
from pr_auto_reviewer.domain.value_objects.advisor_turn_evidence import (
    EMPTY_TEXT,
    AdvisorEvidenceKey,
    AdvisorTurnEvidence,
)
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
from pr_auto_reviewer.domain.value_objects.sub_agent_grade import SubAgentGrade
from pr_auto_reviewer.domain.value_objects.turn_kind import TurnKind
from pr_auto_reviewer.domain.value_objects.turn_parse_result import TurnParseResult


class ConversationTurnProcessor:
    """Send, parse, observe, and route one model response."""

    def __init__(
        self,
        dependencies: AgentConversationDependencies,
        tool_handler: ToolTurnHandler,
        verdict_handler: VerdictTurnHandler,
        recorder: ConversationTranscriptRecorder,
    ) -> None:
        self._dependencies = dependencies
        self._tool_handler = tool_handler
        self._verdict_handler = verdict_handler
        self._recorder = recorder
        self._telemetry = ReviewTelemetry(dependencies.logger)
        self._metadata_recorder = TurnMetadataRecorder()
        self._prompt_renderer: ConversationPromptRendererPort = (
            dependencies.prompt_renderer
        )

    def process(
        self,
        state: ConversationLoopState,
        context: ConversationContext,
    ) -> tuple[bool, Any]:
        """Process one response and return continuation plus optional result."""
        command = context.command
        if (
            state.turn_state.current is ConversationTurnState.RESULT_DELIVERED
            or state.turn_state.current is ConversationTurnState.REPROMPTING
        ):
            state.turn_state = state.turn_state.transition(
                ConversationTurnState.AWAITING_MODEL_TURN
            )
        history_messages = len(state.messages)
        history_tokens = self._telemetry.estimate_history_tokens(state.messages)
        started_at = time.monotonic()
        content = self._dependencies.chat_port.send(
            state.messages,
            purpose=command.purpose,
            session_id=self.budget_session_id(
                command.review_session,
                command.phase_name,
                command.purpose,
                command.subagent_role,
            ),
        )
        transport_duration = time.monotonic() - started_at
        state.guardrails = state.guardrails.advance_turn()
        if not content:
            self._record_peer(
                command,
                state,
                history_messages,
                history_tokens,
                0,
                "empty",
                transport_duration,
            )
            return self.empty_response(state)
        try:
            parsed = self._dispatch_response(content, state, context)
        except Exception as exc:
            self._record_peer(
                command,
                state,
                history_messages,
                history_tokens,
                self._response_chars(content),
                type(exc).__name__,
                transport_duration,
            )
            raise
        self._record_peer(
            command,
            state,
            history_messages,
            history_tokens,
            self._response_chars(content),
            parsed.kind.value,
            transport_duration,
        )
        if parsed.kind is TurnKind.UNPARSEABLE:
            return self.unparseable_response(state)
        state.guardrails = state.guardrails.mark_consecutive_success()
        state.messages.append(
            ConversationMessage(
                role="assistant",
                content=content,
                tool_call=parsed.tool_call,
            )
        )
        return self.route_parsed(parsed, state, context)

    def _record_peer(
        self,
        command: Any,
        state: ConversationLoopState,
        history_messages: int,
        history_tokens: int,
        response_chars: int,
        parse_kind: str,
        duration_seconds: float,
    ) -> None:
        self._telemetry.record_peer_llm_turn(
            review_session=command.review_session,
            phase_name=command.phase_name,
            phase_index=command.phase_index,
            turn=state.guardrails.turn,
            history_messages=history_messages,
            estimated_history_tokens=history_tokens,
            response_chars=response_chars,
            parse_kind=parse_kind,
            duration_seconds=duration_seconds,
            verdict_nudged=state.verdict_nudged,
            purpose=str(command.purpose),
        )

    @staticmethod
    def _response_chars(content: object) -> int:
        return len(content) if isinstance(content, str) else 0

    def empty_response(self, state: ConversationLoopState) -> tuple[bool, Any]:
        """Record an empty response and append its bounded reprompt."""
        decision, state.guardrails = state.guardrails.record_empty_response()
        if decision is ConversationDecision.EXCEEDED_EMPTY:
            raise LlmUnavailableError(
                f"LLM returned empty response "
                f"{state.guardrails.consecutive_empty} consecutive times "
                f"at turn {state.guardrails.turn}"
            )
        state.messages.append(self._prompt_renderer.render(ConversationPrompt.EMPTY_USER, {}))
        return True, None

    def unparseable_response(
        self,
        state: ConversationLoopState,
    ) -> tuple[bool, Any]:
        """Record an unparseable response and append its bounded reprompt."""
        decision, state.guardrails = state.guardrails.record_unparseable_response()
        if (
            decision is ConversationDecision.EXCEEDED_UNPARSEABLE
            or state.verdict_nudged
        ):
            raise UnparseableReviewResponseError(
                f"LLM returned unparseable response "
                f"{state.guardrails.consecutive_unparseable} consecutive "
                f"times at turn {state.guardrails.turn}"
            )
        state.messages.append(
            self._prompt_renderer.render(ConversationPrompt.UNPARSEABLE_USER, {})
        )
        return True, None

    def budget_session_id(
        self,
        review_session: str,
        phase_name: str,
        purpose: ConversationPurpose,
        role: str = "",
    ) -> str:
        """Scope each model agent budget to its phase and role."""
        effective_role = role or ConversationBudgetSession.role_for_purpose(purpose)
        del self
        return ConversationBudgetSession.for_phase(
            review_session, phase_name, effective_role,
        )

    def route_parsed(
        self,
        parsed: TurnParseResult,
        state: ConversationLoopState,
        context: ConversationContext,
    ) -> tuple[bool, Any]:
        """Route parsed output to the tool or verdict collaborator."""
        if parsed.kind is TurnKind.TOOL_CALL and parsed.tool_call is not None:
            return self._tool_handler.process(state, parsed.tool_call, context), None
        state.repeated_tool_call_streak = 0
        if parsed.kind is not TurnKind.VERDICT:
            return True, None
        state.last_verdict = parsed
        return self._verdict_handler.process(state, parsed, context)

    def _dispatch_response(
        self,
        content: str,
        state: ConversationLoopState,
        context: ConversationContext,
    ) -> TurnParseResult:
        """Parse one response, publish evidence, and apply turn advice."""
        parsed = self._dependencies.command_bus.dispatch(
            ParseReviewTurnCommand(content=content)
        )
        self._recorder.publish_parsed(state.guardrails.turn, parsed)
        self._metadata_recorder.record(state, parsed.metadata)
        if parsed.kind is TurnKind.VERDICT:
            return parsed
        if self._dependencies.turn_observer is not None:
            self._apply_observer(parsed, state, context)
        return parsed

    def _apply_observer(
        self,
        parsed: TurnParseResult,
        state: ConversationLoopState,
        context: ConversationContext,
    ) -> None:
        """Apply advisor feedback and handle a blocking directive."""
        observer = self._dependencies.turn_observer
        assert observer is not None
        command = context.command
        tool_call = parsed.tool_call
        arguments = getattr(tool_call, "arguments", {})
        evidence = AdvisorTurnEvidence(
            phase_name=command.phase_name,
            turn_kind=parsed.kind,
            tool_name=getattr(tool_call, "tool_name", EMPTY_TEXT),
            tool_path=str(arguments.get(AdvisorEvidenceKey.TOOL_PATH, EMPTY_TEXT)),
            claim_count=len(parsed.raw_items or []),
        )
        directive = observer.observe(
            evidence,
            command.review_session,
            pr_identifier_service=PRIdentifierService.derive(command.repo_path),
        )
        if directive.blocks_output:
            self._handle_block(directive, state, context)
            return
        state.consecutive_blocks = 0
        if directive.feedback and directive.grade is SubAgentGrade.WHATEVER:
            state.messages.append(
                self._prompt_renderer.render(
                    ConversationPrompt.ADVISOR_FEEDBACK,
                    {"feedback": directive.feedback},
                )
            )

    def _handle_block(
        self,
        directive: Any,
        state: ConversationLoopState,
        context: ConversationContext,
    ) -> None:
        """Append advisor blocking feedback and enforce its retry bound."""
        state.consecutive_blocks += 1
        state.messages.append(
            self._prompt_renderer.render(
                ConversationPrompt.ADVISOR_BLOCK,
                {"feedback": directive.feedback},
            )
        )
        if state.consecutive_blocks < self._dependencies.max_advisor_blocks:
            return
        self._recorder.record(context, state, None)
        raise AdvisorBlockedError(
            f"Advisor blocked phase {context.command.phase_name} after "
            f"{state.consecutive_blocks} blocking grades"
        )
