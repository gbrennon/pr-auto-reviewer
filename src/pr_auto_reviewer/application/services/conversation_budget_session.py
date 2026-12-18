"""Derive isolated budget session identifiers for model agents."""

from __future__ import annotations

from pr_auto_reviewer.domain.value_objects.conversation_purpose import (
    ConversationPurpose,
)


class ConversationBudgetSession:
    """Build stable per-phase identifiers for shared chat-client budgets."""

    @staticmethod
    def for_phase(
        review_session: str,
        phase_name: str,
        role: str = "",
    ) -> str:
        """Return a phase-and-role-scoped session while preserving fallbacks."""
        if not review_session or not phase_name:
            session = review_session or phase_name
        else:
            session = f"{review_session}:phase:{phase_name}"
        return f"{session}:role:{role}" if session and role else session
    @staticmethod
    def role_for_purpose(purpose: ConversationPurpose) -> str:
        """Return the canonical budget role for direct purpose-based callers."""
        roles = {
            ConversationPurpose.REVIEWER_PHASE: "reviewer",
            ConversationPurpose.ENGINEER_PHASE: "engineer",
            ConversationPurpose.ARCHITECT_PHASE: "architect",
            ConversationPurpose.ADVISOR_TURN: "advisor",
            ConversationPurpose.ADVISOR_PHASE: "advisor",
            ConversationPurpose.MANAGER_BRIEF: "manager",
            ConversationPurpose.FINDING_VERIFIER: "verifier",
            ConversationPurpose.ISSUE_CONTENT: "issue-content",
        }
        return roles[purpose]
