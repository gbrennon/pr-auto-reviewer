"""Bounded agentic conversation used to verify findings against source."""

from __future__ import annotations

from typing import Any

from pr_auto_reviewer.application.ports.outbound.agent_chat_port import (
    AgentChatPort,
)
from pr_auto_reviewer.application.ports.outbound.conversation_prompt_renderer_port import (
    ConversationPromptRendererPort,
)
from pr_auto_reviewer.application.services.verification_conversation_request import (
    VerificationConversationRequest,
)
from pr_auto_reviewer.application.services.verification_response_parser import (
    VerificationResponseParser,
)
from pr_auto_reviewer.application.services.verification_turn_processor import (
    VerificationTurnProcessor,
)
from pr_auto_reviewer.application.services.verification_turn_request import (
    VerificationTurnRequest,
)
from pr_auto_reviewer.domain.exceptions.review_budget_exhausted_error import (
    ReviewBudgetExhaustedError,
)
from pr_auto_reviewer.domain.ports.logger_port import LoggerPort
from pr_auto_reviewer.domain.value_objects.conversation_guardrails import (
    ConversationGuardrails,
)
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.conversation_prompt import (
    ConversationPrompt,
)
from pr_auto_reviewer.domain.value_objects.conversation_purpose import (
    ConversationPurpose,
)

_MAX_EMPTY_RESPONSES = 3
_MAX_UNPARSEABLE_RESPONSES = 3


class VerificationConversation:
    """Run a bounded verifier conversation with exploration guardrails."""

    def __init__(
        self,
        dependencies: Any,
        parser: VerificationResponseParser,
    ) -> None:
        self._chat_port: AgentChatPort = dependencies.chat_port
        self._tool_factory = dependencies.tool_factory
        self._prompt_renderer: ConversationPromptRendererPort = (
            dependencies.prompt_renderer
        )
        self._max_turns = dependencies.max_turns
        self._guardrail_scaling = dependencies.guardrail_scaling
        self._parser = parser
        self._logger: LoggerPort = dependencies.logger
        self._turn_processor = VerificationTurnProcessor(
            self._prompt_renderer, self._parser, logger=self._logger
        )

    def run(
        self, request: VerificationConversationRequest
    ) -> tuple[list[dict[str, Any]] | None, list[ConversationMessage]]:
        """Run until verified results, refusal, or bounded exhaustion."""
        messages = self._initial_messages(request)
        base_guardrails = ConversationGuardrails(
            max_turns=self._max_turns,
            max_empty_responses=_MAX_EMPTY_RESPONSES,
            max_unparseable_responses=_MAX_UNPARSEABLE_RESPONSES,
            exploration_required=True,
        )
        guardrails = self._guardrail_scaling.apply(
            base_guardrails,
            readable_file_count=len(request.changed_files),
        )
        tool_service = self._tool_factory(
            request.repo_path, request.changed_files, request.base_sha
        )
        last_tool_signature = None
        repeated_tool_calls = 0
        invalid_tool_calls = 0
        while guardrails.has_turns_remaining():
            guardrails = guardrails.advance_turn()
            self._logger.debug(
                f"Verify turn {guardrails.turn}/{guardrails.max_turns}"
            )
            try:
                content = self._chat_port.send(
                    messages,
                    purpose=ConversationPurpose.FINDING_VERIFIER,
                    session_id=request.session_id,
                )
            except ReviewBudgetExhaustedError:
                self._logger.warning(
                    "Verification chat budget exhausted; aborting"
                )
                return None, messages
            outcome = self._turn_processor.process(
                VerificationTurnRequest(
                    content=content,
                    messages=messages,
                    guardrails=guardrails,
                    tool_service=tool_service,
                    audit=request.audit,
                    last_tool_signature=last_tool_signature,
                    repeated_tool_calls=repeated_tool_calls,
                    invalid_tool_calls=invalid_tool_calls,
                )
            )
            guardrails = outcome.guardrails
            last_tool_signature = outcome.last_tool_signature
            repeated_tool_calls = outcome.repeated_tool_calls
            invalid_tool_calls = outcome.invalid_tool_calls
            if outcome.completed:
                return outcome.results, messages
        self._logger.warning(f"Verification exceeded max turns ({self._max_turns})")
        return None, messages

    def _initial_messages(
        self, request: VerificationConversationRequest
    ) -> list[ConversationMessage]:
        """Build the system and renderer-owned initial user messages."""
        return [
            ConversationMessage(role="system", content=request.system_prompt),
            self._prompt_renderer.render(
                ConversationPrompt.VERIFY_INITIAL_USER,
                {"repo_path": request.repo_path, "audit": request.audit},
            ),
        ]
