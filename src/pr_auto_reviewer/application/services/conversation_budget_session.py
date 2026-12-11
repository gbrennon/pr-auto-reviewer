"""Derive isolated budget session identifiers for model agents."""

from __future__ import annotations


class ConversationBudgetSession:
    """Build stable per-phase identifiers for shared chat-client budgets."""

    @staticmethod
    def for_phase(review_session: str, phase_name: str) -> str:
        """Return a phase-scoped session while preserving legacy fallbacks."""
        if not review_session or not phase_name:
            return review_session or phase_name
        return f"{review_session}:phase:{phase_name}"
