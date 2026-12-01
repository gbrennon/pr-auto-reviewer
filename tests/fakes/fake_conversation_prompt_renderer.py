"""Owned conversation prompt renderer fake for application-layer tests."""

from __future__ import annotations

from collections.abc import Mapping

from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.conversation_prompt import (
    ConversationPrompt,
)


class FakeConversationPromptRenderer:
    """Render conversation prompt kinds into deterministic user messages."""

    def render(
        self,
        prompt: ConversationPrompt,
        context: Mapping[str, object],
    ) -> ConversationMessage:
        """Return a stable message for the supplied prompt."""
        return ConversationMessage(
            role="user",
            content=f"rendered:{prompt.value}",
        )


