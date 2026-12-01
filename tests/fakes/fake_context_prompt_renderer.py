"""Context-preserving conversation prompt renderer fake for tests."""

from __future__ import annotations

from collections.abc import Mapping

from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.conversation_prompt import (
    ConversationPrompt,
)


class FakeContextPromptRenderer:
    """Render deterministic messages while retaining test prompt evidence."""

    def render(
        self,
        prompt: ConversationPrompt,
        context: Mapping[str, object],
    ) -> ConversationMessage:
        """Return a stable message containing the supplied context."""
        context_text = f"\n{dict(context)!r}" if context else ""
        prompt_markers = {
            ConversationPrompt.EXPLORE_BEFORE_VERDICT:
                "\nMUST use the exploration tools",
            ConversationPrompt.REPEATED_TOOL_CALL:
                "\nYou already ran that exact tool call",
            ConversationPrompt.FORCE_VERDICT:
                "\nYou have explored enough. Conclude now",
            ConversationPrompt.SUGGESTIONS_PRAISE:
                "\narchitectural style",
            ConversationPrompt.ADVISOR_BLOCK: "\nADVISOR",
            ConversationPrompt.ADVISOR_FEEDBACK: "\nADVISOR",
            ConversationPrompt.ADVISOR_PHASE_GRADE_SYSTEM:
                "\nimpressive amazing okok whatever",
        }
        audit_marker = (
            "\nfinding_id status reasoning"
            if context.get("audit")
            else ""
        )
        evidence = context.get("tool_evidence")
        evidence_marker = f"\nTool evidence: {evidence}" if evidence else ""
        content = (
            f"rendered:{prompt.value}{context_text}"
            f"{prompt_markers.get(prompt, '')}{audit_marker}"
            f"{evidence_marker}"
        )
        return ConversationMessage(role="user", content=content)
