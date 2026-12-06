"""VerificationTurnRequest — inputs for processing one verifier response."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pr_auto_reviewer.domain.value_objects.conversation_guardrails import (
    ConversationGuardrails,
)
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)


@dataclass(frozen=True)
class VerificationTurnRequest:
    """Inputs needed to process one verifier response."""

    content: str
    messages: list[ConversationMessage]
    guardrails: ConversationGuardrails
    tool_service: Any
    audit: bool
    last_tool_signature: str | None = None
    repeated_tool_calls: int = 0
    invalid_tool_calls: int = 0
