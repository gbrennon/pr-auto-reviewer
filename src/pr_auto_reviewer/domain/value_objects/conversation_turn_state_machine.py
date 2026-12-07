"""Finite-state machine for the agent conversation protocol."""

from __future__ import annotations

from dataclasses import dataclass

from .conversation_turn_state import ConversationTurnState


@dataclass(frozen=True)
class ConversationTurnStateMachine:
    """Validate transitions in the agent conversation protocol."""

    current: ConversationTurnState
    completed_tool_cycles: int = 0

    @classmethod
    def initial(cls) -> ConversationTurnStateMachine:
        """Create a machine ready for the first model response."""
        return cls(ConversationTurnState.AWAITING_MODEL_TURN)

    def transition(
        self,
        target: ConversationTurnState,
    ) -> ConversationTurnStateMachine:
        """Move to an allowed state or reject an invalid handoff."""
        allowed = {
            ConversationTurnState.AWAITING_MODEL_TURN: {
                ConversationTurnState.TOOL_REQUESTED,
                ConversationTurnState.REPROMPTING,
                ConversationTurnState.COMPLETED,
            },
            ConversationTurnState.TOOL_REQUESTED: {
                ConversationTurnState.TOOL_EXECUTED,
            },
            ConversationTurnState.TOOL_EXECUTED: {
                ConversationTurnState.RESULT_DELIVERED,
            },
            ConversationTurnState.RESULT_DELIVERED: {
                ConversationTurnState.AWAITING_MODEL_TURN,
                ConversationTurnState.COMPLETED,
            },
            ConversationTurnState.REPROMPTING: {
                ConversationTurnState.AWAITING_MODEL_TURN,
            },
            ConversationTurnState.COMPLETED: set(),
        }
        if (
            target is ConversationTurnState.COMPLETED
            and self.completed_tool_cycles == 0
        ):
            raise ValueError(
                "invalid conversation transition: verdict lacks a delivered tool result"
            )
        if target not in allowed[self.current]:
            raise ValueError(
                f"invalid conversation transition: "
                f"{self.current.value} -> {target.value}"
            )
        completed_tool_cycles = self.completed_tool_cycles
        if (
            self.current is ConversationTurnState.RESULT_DELIVERED
            and target
            in {
                ConversationTurnState.AWAITING_MODEL_TURN,
                ConversationTurnState.COMPLETED,
            }
        ):
            completed_tool_cycles += 1
        return type(self)(target, completed_tool_cycles)
