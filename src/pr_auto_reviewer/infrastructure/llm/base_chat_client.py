"""BaseChatClient — shared abstractions and budget tracking for LLM chat clients."""

from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod
from typing import Any

import requests

from pr_auto_reviewer.application.ports.outbound.agent_chat_port import (
    AgentChatPort,
)
from pr_auto_reviewer.application.services.review_telemetry import ReviewTelemetry
from pr_auto_reviewer.domain.exceptions.llm_unavailable_error import (
    LlmUnavailableError,
)
from pr_auto_reviewer.domain.exceptions.review_budget_exhausted_error import (
    ReviewBudgetExhaustedError,
)
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.conversation_purpose import (
    ConversationPurpose,
)
from pr_auto_reviewer.infrastructure.llm.chat_attempt import ChatAttempt
from pr_auto_reviewer.infrastructure.llm.chat_client_settings import (
    ChatClientSettings,
)

logger = logging.getLogger(__name__)

_ESTIMATED_CHARS_PER_TOKEN = 2


class BaseChatClient(AgentChatPort, ABC):
    """Abstract base class for LLM chat clients with retry and budget control."""

    def __init__(self, settings: ChatClientSettings) -> None:
        """Initialize the client with fully resolved configuration."""
        self._model = settings.model
        self._host = self._normalize_host(settings.host)
        self._timeout = settings.timeout
        self._max_retries = settings.max_retries
        self._max_llm_calls = settings.max_llm_calls
        self._max_context_tokens = settings.max_context_tokens
        self._max_output_tokens = settings.max_output_tokens
        self._calls_started: dict[tuple[str, ConversationPurpose], int] = {}
        self._telemetry = ReviewTelemetry(logger)

    @property
    def model(self) -> str:
        """Return the configured model identifier."""
        return self._model

    def _normalize_host(self, host: str) -> str:
        """Ensure host URL starts with an HTTP scheme and has no trailing slashes."""
        cleaned = host.strip().rstrip("/")
        if not cleaned.startswith(("http://", "https://")):
            return f"http://{cleaned}"
        return cleaned

    def _estimate_tokens(
        self, messages: list[ConversationMessage]
    ) -> int:
        """Estimate prompt tokens conservatively from message content."""
        return sum(
            max(
                1,
                (len(message.content) + _ESTIMATED_CHARS_PER_TOKEN - 1)
                // _ESTIMATED_CHARS_PER_TOKEN,
            )
            + 4
            for message in messages
        )

    def _group_history(
        self, messages: list[ConversationMessage]
    ) -> list[list[ConversationMessage]]:
        """Group each assistant response with the user messages that follow it."""
        groups: list[list[ConversationMessage]] = []
        current: list[ConversationMessage] = []
        for message in messages:
            if message.role == "assistant" and current:
                groups.append(current)
                current = []
            current.append(message)
        if current:
            groups.append(current)
        return groups

    def _context_prefix(
        self, messages: list[ConversationMessage]
    ) -> tuple[list[ConversationMessage], int]:
        prefix = list(messages[:2])
        prefix_tokens = self._estimate_tokens(prefix)
        if prefix_tokens >= self._max_context_tokens:
            raise LlmUnavailableError(
                "Initial chat prompt exceeds the configured context token budget"
            )
        return prefix, self._max_context_tokens - prefix_tokens

    def _retained_groups(
        self, messages: list[ConversationMessage], remaining_tokens: int
    ) -> list[list[ConversationMessage]]:
        retained: list[list[ConversationMessage]] = []
        for group in reversed(self._group_history(messages[2:])):
            group_tokens = self._estimate_tokens(group)
            if group_tokens <= remaining_tokens:
                retained.append(group)
                remaining_tokens -= group_tokens
        return retained

    def _bounded_messages(
        self,
        prefix: list[ConversationMessage],
        retained_groups: list[list[ConversationMessage]],
        omitted_count: int,
    ) -> list[ConversationMessage]:
        marker = ConversationMessage(
            role="user",
            content=(
                f"[{omitted_count} earlier messages omitted to stay within "
                f"the {self._max_context_tokens}-token context budget.]"
            ),
        )
        retained = [
            message
            for group in reversed(retained_groups)
            for message in group
        ]
        return [*prefix, marker, *retained]

    def _fit_bounded_messages(
        self,
        messages: list[ConversationMessage],
        prefix: list[ConversationMessage],
        groups: list[list[ConversationMessage]],
    ) -> list[ConversationMessage]:
        bounded = self._bounded_messages(
            prefix, groups, len(messages) - len(prefix)
        )
        while groups and self._estimate_tokens(bounded) > self._max_context_tokens:
            groups.pop()
            bounded = self._bounded_messages(
                prefix, groups, len(messages) - len(prefix)
            )
        if self._estimate_tokens(bounded) > self._max_context_tokens:
            raise LlmUnavailableError(
                "Chat history cannot fit within the configured context token budget"
            )
        return bounded

    def _bound_context(
        self, messages: list[ConversationMessage]
    ) -> list[ConversationMessage]:
        """Keep the initial prompt and newest complete turns in the budget."""
        if self._max_context_tokens <= 0:
            return messages
        estimated_tokens = self._estimate_tokens(messages)
        if estimated_tokens <= self._max_context_tokens:
            return messages
        prefix, remaining_tokens = self._context_prefix(messages)
        groups = self._retained_groups(messages, remaining_tokens)
        bounded = self._fit_bounded_messages(messages, prefix, groups)
        logger.warning(
            "Bounded chat history from %d to %d messages "
            "(estimated tokens %d to %d)",
            len(messages),
            len(bounded),
            estimated_tokens,
            self._estimate_tokens(bounded),
        )
        return bounded

    def send(
        self,
        messages: list[ConversationMessage],
        *,
        purpose: ConversationPurpose = ConversationPurpose.REVIEWER_PHASE,
        session_id: str = "",
        structured_output: bool = False,
    ) -> str:
        """Send one isolated context with retry loop and budget tracking."""
        bounded_messages = self._bound_context(messages)
        call_index = self._reserve_call(session_id, purpose)
        started_at = time.monotonic()
        logger.info(
            "LLM chat call %s starting (%d messages in history)",
            self._describe_call(call_index),
            len(bounded_messages),
        )
        url = self._endpoint_url()
        payload = self._format_payload(
            bounded_messages,
            structured_output=structured_output,
        )
        for attempt in range(self._max_retries):
            request = ChatAttempt(
                url=url,
                payload=payload,
                attempt=attempt,
                call_index=call_index,
                started_at=started_at,
                messages_count=len(bounded_messages),
                session_id=session_id,
                purpose=str(purpose),
                estimated_history_tokens=self._estimate_tokens(bounded_messages),
                attempt_started_at=(
                    started_at if attempt == 0 else time.monotonic()
                ),
            )
            try:
                return self._execute_attempt_with_logging(request)
            except requests.RequestException as exc:
                self._handle_attempt_failure(exc, request)
        raise LlmUnavailableError("All chat requests exhausted")

    def reset_budget(self) -> None:
        """Reset the per-review call counter so a new review starts fresh."""
        self._calls_started.clear()

    def _reserve_call(
        self, session_id: str, purpose: ConversationPurpose,
    ) -> int:
        """Reserve one call slot for the isolated agent session."""
        scope = (session_id, purpose)
        call_index = self._calls_started.get(scope, 0) + 1
        if (
            self._max_llm_calls is not None
            and call_index > self._max_llm_calls
        ):
            raise ReviewBudgetExhaustedError(
                f"LLM call budget of {self._max_llm_calls} exhausted; "
                "refusing to send another chat request"
            )
        self._calls_started[scope] = call_index
        return call_index

    def _review_session(self, session_id: str) -> str:
        """Extract the review session from the scoped chat session."""
        return session_id.split(":phase:", 1)[0]

    def _phase_name(self, session_id: str) -> str:
        """Extract the phase name from the scoped chat session."""
        parts = session_id.split(":phase:", 1)
        if len(parts) != 2:
            return ""
        return parts[1].split(":role:", 1)[0]

    def _describe_call(self, call_index: int) -> str:
        """Render the budget-aware label used in call log lines."""
        if self._max_llm_calls is None:
            return f"#{call_index}"
        return f"#{call_index}/{self._max_llm_calls}"

    def _sleep_backoff(self, attempt: int) -> None:
        """Pause execution using exponential backoff before the next attempt."""
        time.sleep(2**attempt)

    @abstractmethod
    def _endpoint_url(self) -> str:
        """Return the full HTTP endpoint URL for the chat request."""
        ...

    @abstractmethod
    def _format_payload(
        self,
        messages: list[ConversationMessage],
        *,
        structured_output: bool = False,
    ) -> dict[str, Any]:
        """Format domain conversation messages into backend-specific JSON payload."""
        ...

    @abstractmethod
    def _send_attempt(
        self,
        url: str,
        payload: dict[str, Any],
        attempt: int,
        started_at: float,
    ) -> str:
        """Send a single HTTP request attempt and return the accumulated string."""
        ...

    def _execute_attempt_with_logging(self, request: ChatAttempt) -> str:
        """Execute one attempt and log success."""
        result = self._send_attempt(
            request.url,
            request.payload,
            request.attempt,
            request.started_at,
        )
        elapsed = self._attempt_elapsed(request)
        logger.info(
            "LLM chat call %s finished in %.1fs "
            "(%d chars, %d messages in history)",
            self._describe_call(request.call_index),
            elapsed,
            len(result),
            request.messages_count,
        )
        self._telemetry.record_transport_attempt(
            review_session=self._review_session(request.session_id),
            phase_name=self._phase_name(request.session_id),
            call_index=request.call_index,
            attempt=request.attempt + 1,
            history_messages=request.messages_count,
            estimated_history_tokens=request.estimated_history_tokens,
            duration_seconds=elapsed,
            outcome="completed",
        )
        return result

    def _attempt_elapsed(self, request: ChatAttempt) -> float:
        """Return elapsed time for this HTTP attempt, excluding prior retries."""
        started_at = request.attempt_started_at
        return time.monotonic() - (
            started_at if started_at is not None else request.started_at
        )

    def _handle_attempt_failure(
        self, exc: requests.RequestException, request: ChatAttempt
    ) -> None:
        """Log attempt failure and sleep or raise if attempts are exhausted."""
        elapsed = self._attempt_elapsed(request)
        logger.info(
            "LLM chat call %s failed after %.1fs",
            self._describe_call(request.call_index),
            elapsed,
        )
        self._telemetry.record_transport_attempt(
            review_session=self._review_session(request.session_id),
            phase_name=self._phase_name(request.session_id),
            call_index=request.call_index,
            attempt=request.attempt + 1,
            history_messages=request.messages_count,
            estimated_history_tokens=request.estimated_history_tokens,
            duration_seconds=elapsed,
            outcome=type(exc).__name__,
        )
        if request.attempt == self._max_retries - 1:
            raise LlmUnavailableError(
                f"Chat request to {request.url} failed after "
                f"{self._max_retries} attempts: {exc}"
            ) from exc
        logger.warning(
            "Chat attempt %d/%d failed (%s), retrying...",
            request.attempt + 1,
            self._max_retries,
            exc,
        )
        self._sleep_backoff(request.attempt)
