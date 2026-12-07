"""VerificationTurnOutcome — result of processing one verifier response."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pr_auto_reviewer.domain.value_objects.conversation_guardrails import (
    ConversationGuardrails,
)


@dataclass(frozen=True)
class VerificationTurnOutcome:
    """Result of processing one verifier response."""

    guardrails: ConversationGuardrails
    completed: bool
    results: list[dict[str, Any]] | None = None
    last_tool_signature: str | None = None
    repeated_tool_calls: int = 0
    invalid_tool_calls: int = 0
