"""Finite-state values for one agent conversation turn cycle."""

from enum import Enum


class ConversationTurnState(Enum):
    """States in the tool-call and verdict handoff protocol."""

    AWAITING_MODEL_TURN = "awaiting_model_turn"
    TOOL_REQUESTED = "tool_requested"
    TOOL_EXECUTED = "tool_executed"
    RESULT_DELIVERED = "result_delivered"
    REPROMPTING = "reprompting"
    COMPLETED = "completed"
