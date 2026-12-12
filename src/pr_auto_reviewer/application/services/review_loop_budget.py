"""Mutable conversation budget shared by one top-level review."""

from __future__ import annotations

from dataclasses import dataclass

from pr_auto_reviewer.domain.exceptions.review_budget_exhausted_error import (
    ReviewBudgetExhaustedError,
)


@dataclass
class ReviewLoopBudget:
    """Track and reserve the finite conversation slots for one review."""

    max_conversations: int
    conversations_started: int = 0

    def reserve_conversation(self) -> None:
        """Reserve one conversation slot or fail before dispatching it."""
        if self.conversations_started >= self.max_conversations:
            raise ReviewBudgetExhaustedError(
                "Review conversation budget exhausted"
            )
        self.conversations_started += 1
