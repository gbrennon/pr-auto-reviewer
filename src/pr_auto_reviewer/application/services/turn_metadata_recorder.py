"""Record optional metadata from agent conversation turns."""

from __future__ import annotations

from typing import Any

from pr_auto_reviewer.application.dtos.agent_conversation_loop_state import (
    ConversationLoopState,
)


class TurnMetadataRecorder:
    """Apply optional turn metadata to mutable conversation state."""

    def record(
        self,
        state: ConversationLoopState,
        metadata: dict[str, Any] | None,
    ) -> None:
        """Accumulate non-empty praise and suggestion collections."""
        if not metadata:
            return
        if metadata.get("praise"):
            state.accumulated_praise = list(metadata["praise"])
        if metadata.get("suggestions"):
            state.accumulated_suggestions = list(metadata["suggestions"])
