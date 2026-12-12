"""Request value object for advisor adjudication of one phase result."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.review_execution_context import (
    ReviewExecutionContext,
)


@dataclass(frozen=True)
class PhaseAdjudicationRequest:
    """Phase evidence and restart callback supplied to the adjudicator."""

    phase_result: PhaseResult
    context: ReviewExecutionContext
    prompt: str
    assignment: str
    rerun: Callable[
        [str, frozenset[str], tuple[ConversationMessage, ...]], PhaseResult
    ]
