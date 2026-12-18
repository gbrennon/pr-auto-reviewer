from types import SimpleNamespace

import pytest

from pr_auto_reviewer.application.services.verdict_turn_handler import (
    VerdictTurnHandler,
)
from pr_auto_reviewer.domain.exceptions.review_pause_requested_error import (
    ReviewPauseRequestedError,
)
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.conversation_purpose import (
    ConversationPurpose,
)
from pr_auto_reviewer.domain.value_objects.review_execution_control import (
    ReviewExecutionControl,
)


def test_final_fallback_pause_callback_stops_second_model_request() -> None:
    handler = object.__new__(VerdictTurnHandler)
    model_calls: list[int] = []
    handler._final_attempt = lambda messages, command: (
        model_calls.append(1) or ("unparseable response", None, True)
    )
    state = SimpleNamespace(
        messages=[ConversationMessage(role="system", content="system")],
        coverage=SimpleNamespace(read_file_paths=set()),
    )
    context = SimpleNamespace(
        command=SimpleNamespace(
            review_session="session-1",
            phase_name="branch",
            purpose=ConversationPurpose.REVIEWER_PHASE,
        )
    )
    control = ReviewExecutionControl(
        checkpoint_id="checkpoint-1",
        repository="owner/repo",
        pr_number=1,
        head_sha="sha",
        review_session="session-1",
        review_start_time=1.0,
        active_elapsed_seconds=601.0,
        segment_start_time=1.0,
        threshold_seconds=600,
        next_resume_cycle=2,
    )

    def pause_after_response(result) -> None:
        raise ReviewPauseRequestedError("pause", control, "branch", 1)

    with pytest.raises(ReviewPauseRequestedError):
        handler.request_final(
            state,
            context,
            on_completed_turn=pause_after_response,
        )

    assert model_calls == [1]
    assert state.messages[-1].content == "unparseable response"

def test_final_fallback_does_not_time_empty_or_unavailable_response() -> None:
    handler = object.__new__(VerdictTurnHandler)
    model_calls: list[int] = []
    completed: list[object] = []
    handler._final_attempt = lambda messages, command: (
        model_calls.append(1) or (None, None, False)
    )
    state = SimpleNamespace(
        messages=[ConversationMessage(role="system", content="system")],
        coverage=SimpleNamespace(read_file_paths=set()),
    )
    context = SimpleNamespace(
        command=SimpleNamespace(
            review_session="session-1",
            phase_name="branch",
            purpose=ConversationPurpose.REVIEWER_PHASE,
        )
    )

    result = handler.request_final(
        state,
        context,
        on_completed_turn=completed.append,
    )

    assert result == (None, None)
    assert model_calls == [1, 1]
    assert completed == []
