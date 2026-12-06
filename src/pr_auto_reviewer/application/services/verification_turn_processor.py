"""VerificationTurnProcessor — processes one verifier response."""

from __future__ import annotations

import json
from typing import Any

from pr_auto_reviewer.application.ports.outbound.conversation_prompt_renderer_port import (
    ConversationPromptRendererPort,
)
from pr_auto_reviewer.application.services.verification_response_parser import (
    VerificationResponseParser,
)
from pr_auto_reviewer.application.services.verification_turn_outcome import (
    VerificationTurnOutcome,
)
from pr_auto_reviewer.application.services.verification_turn_request import (
    VerificationTurnRequest,
)
from pr_auto_reviewer.domain.ports.logger_port import LoggerPort
from pr_auto_reviewer.domain.value_objects.conversation_decision import (
    ConversationDecision,
)
from pr_auto_reviewer.domain.value_objects.conversation_guardrails import (
    ConversationGuardrails,
)
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.conversation_prompt import (
    ConversationPrompt,
)


_MAX_REPEATED_TOOL_CALLS = 3
_MAX_INVALID_TOOL_CALLS = 3

class VerificationTurnProcessor:
    """Process one verifier response and update conversation messages."""

    def __init__(
        self,
        prompt_renderer: ConversationPromptRendererPort,
        parser: VerificationResponseParser,
        logger: LoggerPort,
    ) -> None:
        self._prompt_renderer = prompt_renderer
        self._parser = parser
        self._logger = logger

    def process(self, request: VerificationTurnRequest) -> VerificationTurnOutcome:
        """Classify one response as a retry, tool turn, verdict, or abort."""
        if not request.content:
            return self._failure(
                request.messages, request.guardrails, request.audit, empty=True
            )
        parsed = self._parser.parse(request.content)
        if parsed is None:
            return self._failure(
                request.messages, request.guardrails, request.audit, empty=False
            )
        guardrails = request.guardrails.mark_consecutive_success()
        request.messages.append(
            ConversationMessage(role="assistant", content=request.content)
        )
        if isinstance(parsed, list):
            return self._verdict(request.messages, guardrails, parsed)
        return self._tool(
            request.messages, guardrails, request.tool_service, parsed, request,
        )

    def _failure(
        self,
        messages: list[ConversationMessage],
        guardrails: ConversationGuardrails,
        audit: bool,
        empty: bool,
    ) -> VerificationTurnOutcome:
        """Record a failed response and append its renderer-owned reprompt."""
        if empty:
            decision, next_guardrails = guardrails.record_empty_response()
            prompt = ConversationPrompt.VERIFY_EMPTY_USER
            count = next_guardrails.consecutive_empty
            label = "empty"
        else:
            decision, next_guardrails = guardrails.record_unparseable_response()
            prompt = ConversationPrompt.VERIFY_UNPARSEABLE_USER
            count = next_guardrails.consecutive_unparseable
            label = "unparseable"
        if decision in {
            ConversationDecision.EXCEEDED_EMPTY,
            ConversationDecision.EXCEEDED_UNPARSEABLE,
        }:
            self._logger.warning(
                f"Verification: {count} consecutive {label} responses; aborting"
            )
            return VerificationTurnOutcome(next_guardrails, completed=True)
        self._logger.debug(
            f"Empty or unparseable response at verify turn {guardrails.turn}; "
            "reprompting"
        )
        messages.append(self._prompt_renderer.render(prompt, {"audit": audit}))
        return VerificationTurnOutcome(next_guardrails, completed=False)

    def _verdict(
        self,
        messages: list[ConversationMessage],
        guardrails: ConversationGuardrails,
        results: list[dict[str, Any]],
    ) -> VerificationTurnOutcome:
        """Accept results only after the exploration guardrail is satisfied."""
        decision, next_guardrails = guardrails.judge_verdict()
        if decision is ConversationDecision.DEMAND_EXPLORATION:
            self._logger.debug(
                "Verifier produced results with no tool calls; demanding exploration"
            )
            return VerificationTurnOutcome(next_guardrails, completed=False)
        if decision is ConversationDecision.REFUSED_EXPLORATION:
            self._logger.warning(
                f"Model refused exploration after {next_guardrails.demands_issued} "
                "demand(s); aborting"
            )
            return VerificationTurnOutcome(next_guardrails, completed=True)
        self._logger.debug(
            f"Got verification results at turn {next_guardrails.turn}"
        )
        return VerificationTurnOutcome(next_guardrails, completed=True, results=results)

    def _tool(
        self,
        messages: list[ConversationMessage],
        guardrails: ConversationGuardrails,
        tool_service: Any,
        parsed: dict[str, Any],
        request: VerificationTurnRequest,
    ) -> VerificationTurnOutcome:
        """Execute one exploration call and append its serialized result."""
        guardrails = guardrails.record_tool_call()
        action = parsed["action"]
        args = parsed.get("args", "")
        self._logger.debug(
            f"Verify tool call — action={action} args={str(args)[:200]}"
        )
        signature = json.dumps(parsed, sort_keys=True, default=str)
        repeated_tool_calls = (
            request.repeated_tool_calls + 1
            if signature == request.last_tool_signature
            else 1
        )
        result = tool_service.execute(action, args)
        result_json = json.dumps(result)
        self._logger.debug(
            f"Tool result ({len(result_json)} chars): {result_json[:300]}"
        )
        messages.append(ConversationMessage(role="user", content=result_json))
        invalid_tool_calls = request.invalid_tool_calls + int(
            isinstance(result, dict) and result.get("status") == "error"
        )
        if repeated_tool_calls >= _MAX_REPEATED_TOOL_CALLS:
            self._logger.warning("Verification repeated one tool call; aborting")
            return VerificationTurnOutcome(guardrails, completed=True)
        if invalid_tool_calls >= _MAX_INVALID_TOOL_CALLS:
            self._logger.warning("Verification issued invalid tool calls; aborting")
            return VerificationTurnOutcome(guardrails, completed=True)
        if guardrails.tool_calls >= guardrails.max_tool_calls:
            self._logger.warning(
                f"Verification reached tool budget ({guardrails.max_tool_calls}); "
                "aborting instead of allowing unbounded exploration"
            )
            return VerificationTurnOutcome(guardrails, completed=True)
        return VerificationTurnOutcome(
            guardrails,
            completed=False,
            last_tool_signature=signature,
            repeated_tool_calls=repeated_tool_calls,
            invalid_tool_calls=invalid_tool_calls,
        )
