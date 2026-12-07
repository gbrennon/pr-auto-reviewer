import pytest

from pr_auto_reviewer.domain.value_objects.conversation_turn_state import (
    ConversationTurnState,
)
from pr_auto_reviewer.domain.value_objects.conversation_turn_state_machine import (
    ConversationTurnStateMachine,
)


class TestConversationTurnStateMachine:
    def test_tool_cycle_reaches_result_delivered(self) -> None:
        state = ConversationTurnStateMachine.initial()

        state = state.transition(ConversationTurnState.TOOL_REQUESTED)
        state = state.transition(ConversationTurnState.TOOL_EXECUTED)
        state = state.transition(ConversationTurnState.RESULT_DELIVERED)

        assert state.current is ConversationTurnState.RESULT_DELIVERED

    def test_result_delivery_returns_to_awaiting_model_turn(self) -> None:
        state = ConversationTurnStateMachine(
            ConversationTurnState.RESULT_DELIVERED,
        )

        next_state = state.transition(ConversationTurnState.AWAITING_MODEL_TURN)

        assert next_state.current is ConversationTurnState.AWAITING_MODEL_TURN

    def test_completed_requires_a_delivered_tool_result(self) -> None:
        state = ConversationTurnStateMachine.initial()
        state = state.transition(ConversationTurnState.TOOL_REQUESTED)
        state = state.transition(ConversationTurnState.TOOL_EXECUTED)
        state = state.transition(ConversationTurnState.RESULT_DELIVERED)
        state = state.transition(ConversationTurnState.AWAITING_MODEL_TURN)

        completed = state.transition(ConversationTurnState.COMPLETED)

        assert completed.completed_tool_cycles == 1

    def test_invalid_transition_is_rejected(self) -> None:
        state = ConversationTurnStateMachine.initial()

        with pytest.raises(ValueError, match="delivered tool result"):
            state.transition(ConversationTurnState.COMPLETED)

        requested = state.transition(ConversationTurnState.TOOL_REQUESTED)
        with pytest.raises(ValueError, match="invalid conversation transition"):
            requested.transition(ConversationTurnState.AWAITING_MODEL_TURN)
