"""ConversationPromptRendererPort — protocol for rendering conversation messages."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.conversation_prompt import (
    ConversationPrompt,
)


class ConversationPromptRendererPort(Protocol):
    """Render one conversation-message template into a typed message.

    Application services depend on this protocol; only the composition
    root wires a concrete adapter.  No application module may import
    an infrastructure renderer class directly.
    """

    def render(
        self,
        prompt: ConversationPrompt,
        context: Mapping[str, object],
    ) -> ConversationMessage:
        """Render *prompt* with *context* into a :class:`ConversationMessage`."""
        ...
