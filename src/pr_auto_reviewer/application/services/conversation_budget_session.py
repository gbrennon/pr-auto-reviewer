"""Derive isolated budget session identifiers for model agents."""

from __future__ import annotations


class ConversationBudgetSession:
    """Build stable per-phase identifiers for shared chat-client budgets."""

    @staticmethod
    def for_phase(
        review_session: str,
        phase_name: str,
        subagent_role: str = "",
    ) -> str:
        """Return a phase-and-role-scoped session while preserving fallbacks."""
        session = review_session or phase_name
        if not session:
            return subagent_role
        if not review_session or not phase_name:
            return session
        session = f"{session}:phase:{phase_name}"
        role = subagent_role.strip()
        return f"{session}:role:{role}" if role else session
