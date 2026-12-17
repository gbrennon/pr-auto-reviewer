from __future__ import annotations

from unittest.mock import MagicMock

from pr_auto_reviewer.application.services.daemon_runtime_state_event_handler import (
    DaemonRuntimeStateEventHandler,
)
from pr_auto_reviewer.domain.messages.events.phase_completed_event import (
    PhaseCompletedEvent,
)
from pr_auto_reviewer.domain.messages.events.review_phase_started_event import (
    ReviewPhaseStartedEvent,
)
from pr_auto_reviewer.domain.messages.events.review_turn_parsed_event import (
    ReviewTurnParsedEvent,
)
from pr_auto_reviewer.domain.value_objects.active_review_progress import (
    ActiveReviewProgress,
)
from pr_auto_reviewer.domain.value_objects.daemon_runtime_status import (
    DaemonRuntimeStatus,
)
from pr_auto_reviewer.domain.value_objects.daemon_state import DaemonState
from pr_auto_reviewer.domain.value_objects.tool_call import ToolCall
from pr_auto_reviewer.domain.value_objects.turn_kind import TurnKind
from pr_auto_reviewer.domain.value_objects.turn_parse_result import (
    TurnParseResult,
)


class TestDaemonRuntimeStateEventHandler:
    """Verifies event handler updates active review progress on domain events."""

    def test_updates_phase_on_phase_completed_event(self) -> None:
        state_port = MagicMock()
        status = DaemonRuntimeStatus(
            pid=123,
            daemon_mode=True,
            state=DaemonState.REVIEWING,
            updated_at="2026-11-09T18:00:00Z",
            poll_interval_seconds=600,
            allowed_repositories=("owner/repo",),
            current_review=ActiveReviewProgress(
                repository="owner/repo",
                pr_number=42,
                pr_title="PR title",
                head_sha="sha123",
                started_at="2026-11-09T18:00:00Z",
            ),
        )
        state_port.read_status.return_value = status
        handler = DaemonRuntimeStateEventHandler(state_port)
        event = PhaseCompletedEvent(
            phase_name="Bug Hunt",
            phase_result=MagicMock(),
            total_findings=2,
        )

        handler.handle_phase_completed(event)

        assert state_port.record_status.called
        recorded = state_port.record_status.call_args[0][0]
        assert recorded.current_review.phase_name == "Bug Hunt"
    def test_phase_started_merges_metadata_and_resets_stale_turn_details(
        self,
    ) -> None:
        state_port = MagicMock()
        status = DaemonRuntimeStatus(
            pid=123,
            daemon_mode=True,
            state=DaemonState.REVIEWING,
            updated_at="2026-11-09T18:00:00Z",
            poll_interval_seconds=600,
            allowed_repositories=("owner/repo",),
            current_review=ActiveReviewProgress(
                repository="owner/repo",
                pr_number=42,
                pr_title="PR title",
                head_sha="sha123",
                started_at="2026-11-09T18:00:00Z",
                phase_name="Old phase",
                phase_index=2,
                total_phases=3,
                subagent_role="architect",
                current_turn=7,
                max_turns=18,
                last_tool_call="git_diff",
                last_tool_args="{}",
            ),
        )
        state_port.read_status.return_value = status
        handler = DaemonRuntimeStateEventHandler(state_port)

        handler.handle_phase_started(ReviewPhaseStartedEvent(
            phase_name="Bug Hunt",
            phase_index=1,
            total_phases=4,
            subagent_role="engineer",
            max_turns=14,
        ))

        recorded = state_port.record_status.call_args[0][0]
        review = recorded.current_review
        assert review.phase_name == "Bug Hunt"
        assert review.phase_index == 1
        assert review.total_phases == 4
        assert review.subagent_role == "engineer"
        assert review.current_turn == 0
        assert review.max_turns == 14
        assert review.last_tool_call == ""
        assert review.last_tool_args == ""

    def test_phase_started_clears_stale_pause_telemetry_on_resume(self) -> None:
        state_port = MagicMock()
        status = DaemonRuntimeStatus(
            pid=123,
            daemon_mode=True,
            state=DaemonState.REVIEWING,
            updated_at="2026-11-09T18:00:00Z",
            poll_interval_seconds=600,
            allowed_repositories=("owner/repo",),
            current_review=ActiveReviewProgress(
                repository="owner/repo",
                pr_number=42,
                pr_title="PR title",
                head_sha="sha123",
                started_at="2026-11-09T18:00:00Z",
            ),
            pause_reason="review_threshold_exceeded",
            checkpoint_phase_name="old",
            checkpoint_phase_index=2,
            checkpoint_turn=7,
            next_resume_cycle=4,
        )
        state_port.read_status.return_value = status
        handler = DaemonRuntimeStateEventHandler(state_port)

        handler.handle_phase_started(
            ReviewPhaseStartedEvent(
                phase_name="Resumed phase",
                phase_index=1,
                total_phases=2,
                subagent_role="engineer",
                max_turns=8,
            )
        )

        recorded = state_port.record_status.call_args[0][0]
        assert recorded.pause_reason is None
        assert recorded.checkpoint_phase_name is None
        assert recorded.checkpoint_phase_index is None
        assert recorded.checkpoint_turn is None
        assert recorded.next_resume_cycle is None

    def test_updates_turn_and_tool_on_turn_parsed_event(self) -> None:
        state_port = MagicMock()
        status = DaemonRuntimeStatus(
            pid=123,
            daemon_mode=True,
            state=DaemonState.REVIEWING,
            updated_at="2026-11-09T18:00:00Z",
            poll_interval_seconds=600,
            allowed_repositories=("owner/repo",),
            current_review=ActiveReviewProgress(
                repository="owner/repo",
                pr_number=42,
                pr_title="PR title",
                head_sha="sha123",
                started_at="2026-11-09T18:00:00Z",
                phase_name="Bug Hunt",
                phase_index=1,
                total_phases=4,
                subagent_role="engineer",
                max_turns=14,
            ),
        )
        state_port.read_status.return_value = status
        handler = DaemonRuntimeStateEventHandler(state_port)
        tool = ToolCall(tool_name="read_file", arguments={"file": "foo.py"})
        event = ReviewTurnParsedEvent(
            turn_number=4,
            result=TurnParseResult(
                kind=TurnKind.TOOL_CALL,
                tool_call=tool,
            ),
        )

        handler.handle_turn_parsed(event)

        assert state_port.record_status.called
        recorded = state_port.record_status.call_args[0][0]
        assert recorded.current_review.current_turn == 4
        assert recorded.current_review.last_tool_call == "read_file"
        assert recorded.current_review.phase_name == "Bug Hunt"
        assert recorded.current_review.phase_index == 1
        assert recorded.current_review.total_phases == 4
        assert recorded.current_review.subagent_role == "engineer"
        assert recorded.current_review.max_turns == 14
    def test_redacts_sensitive_tool_arguments_in_runtime_status(self) -> None:
        state_port = MagicMock()
        status = DaemonRuntimeStatus(
            pid=123,
            daemon_mode=True,
            state=DaemonState.REVIEWING,
            updated_at="2026-11-09T18:00:00Z",
            poll_interval_seconds=600,
            allowed_repositories=("owner/repo",),
            current_review=ActiveReviewProgress(
                repository="owner/repo",
                pr_number=42,
                pr_title="PR title",
                head_sha="sha123",
                started_at="2026-11-09T18:00:00Z",
            ),
        )
        state_port.read_status.return_value = status
        handler = DaemonRuntimeStateEventHandler(state_port)
        event = ReviewTurnParsedEvent(
            turn_number=4,
            result=TurnParseResult(
                kind=TurnKind.TOOL_CALL,
                tool_call=ToolCall(
                    tool_name="read_file",
                    arguments={
                        "path": "src/app.py",
                        "token": "RAW_TOKEN",
                        "password": "RAW_PASSWORD",
                    },
                ),
            ),
        )

        handler.handle_turn_parsed(event)

        recorded = state_port.record_status.call_args[0][0]
        assert recorded.current_review.last_tool_call == "read_file"
        assert "RAW_TOKEN" not in recorded.current_review.last_tool_args
        assert "RAW_PASSWORD" not in recorded.current_review.last_tool_args
        assert "src/app.py" in recorded.current_review.last_tool_args
