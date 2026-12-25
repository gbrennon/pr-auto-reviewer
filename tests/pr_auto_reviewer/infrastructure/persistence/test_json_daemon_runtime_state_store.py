from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from pr_auto_reviewer.domain.exceptions.review_checkpoint_claim_lost_error import (
    ReviewCheckpointClaimLostError,
)
from pr_auto_reviewer.domain.value_objects.active_review_progress import (
    ActiveReviewProgress,
)
from pr_auto_reviewer.domain.value_objects.daemon_runtime_status import (
    DaemonRuntimeStatus,
)
from pr_auto_reviewer.domain.value_objects.daemon_state import DaemonState
from pr_auto_reviewer.domain.value_objects.review_checkpoint import ReviewCheckpoint
from pr_auto_reviewer.infrastructure.persistence.json_daemon_runtime_state_store import (
    JsonDaemonRuntimeStateStore,
)


class TestJsonDaemonRuntimeStateStore:
    """Verifies atomic recording and deserialization of daemon runtime state."""

    def test_read_returns_none_when_state_file_does_not_exist(
        self, tmp_path: Path,
    ) -> None:
        state_path = tmp_path / "daemon-status.json"
        store = JsonDaemonRuntimeStateStore(state_path)

        result = store.read_status()

        assert result is None

    def test_record_and_read_idle_status(self, tmp_path: Path) -> None:
        state_path = tmp_path / "daemon-status.json"
        store = JsonDaemonRuntimeStateStore(state_path)
        status = DaemonRuntimeStatus(
            pid=12345,
            daemon_mode=True,
            state=DaemonState.IDLE,
            updated_at="2026-11-09T18:00:00Z",
            poll_interval_seconds=600,
            allowed_repositories=("repo/a", "repo/b"),
            current_cycle=2,
            next_cycle_at="2026-11-09T18:10:00Z",
        )

        store.record_status(status)
        result = store.read_status()

        assert result is not None
        assert result.pid == 12345
        assert result.daemon_mode is True
        assert result.state == DaemonState.IDLE
        assert result.poll_interval_seconds == 600
        assert result.allowed_repositories == ("repo/a", "repo/b")
        assert result.current_cycle == 2
        assert result.next_cycle_at == "2026-11-09T18:10:00Z"
        assert result.current_review is None

    def test_record_and_read_reviewing_status(self, tmp_path: Path) -> None:
        state_path = tmp_path / "daemon-status.json"
        store = JsonDaemonRuntimeStateStore(state_path)
        review = ActiveReviewProgress(
            repository="owner/repo",
            pr_number=42,
            pr_title="Add telemetry",
            head_sha="abc1234",
            started_at="2026-11-09T18:05:00Z",
            phase_name="Bug Hunt — Diff",
            phase_index=1,
            total_phases=3,
            subagent_role="engineer",
            current_turn=3,
            max_turns=11,
            last_tool_call="read_file",
            last_tool_args="src/main.py",
            lifecycle_state="turn_in_progress",
            activity_message="Turn 3: read_file",
        )
        status = DaemonRuntimeStatus(
            pid=12345,
            daemon_mode=True,
            state=DaemonState.REVIEWING,
            updated_at="2026-11-09T18:06:00Z",
            poll_interval_seconds=600,
            allowed_repositories=("owner/repo",),
            current_cycle=1,
            current_review=review,
        )

        store.record_status(status)
        result = store.read_status()

        assert result is not None
        assert result.state == DaemonState.REVIEWING
        assert result.current_review is not None
        assert result.current_review.repository == "owner/repo"
        assert result.current_review.pr_number == 42
        assert result.current_review.phase_name == "Bug Hunt — Diff"
        assert result.current_review.phase_index == 1
        assert result.current_review.total_phases == 3
        assert result.current_review.subagent_role == "engineer"
        assert result.current_review.current_turn == 3
        assert result.current_review.max_turns == 11
        assert result.current_review.last_tool_call == "read_file"
        assert result.current_review.last_tool_args == "src/main.py"
        assert result.current_review.lifecycle_state == "turn_in_progress"
        assert result.current_review.activity_message == "Turn 3: read_file"

    def test_checkpoint_round_trip_and_single_claim(self, tmp_path: Path) -> None:
        state_path = tmp_path / "daemon-status.json"
        checkpoint = ReviewCheckpoint(
            checkpoint_id="checkpoint-1",
            repository="owner/repo",
            pr_number=1,
            head_sha="sha",
            review_session="session-1",
            review_start_time=1.0,
            active_elapsed_seconds=2.0,
            segment_start_time=3.0,
            threshold_seconds=600,
            next_resume_cycle=2,
            phase_name="branch",
            phase_index=1,
            current_turn=4,
            messages=(("user", "inspect"),),
            counters=(("tool_calls", 2),),
            tool_evidence=(("read_file", "src/main.py"),),
            claimed=False,
            turn_state="result_delivered",
            completed_tool_cycles=1,
        )
        first = JsonDaemonRuntimeStateStore(state_path)
        second = JsonDaemonRuntimeStateStore(state_path)

        first.save_checkpoint(checkpoint)

        loaded = second.read_checkpoint("owner/repo", 1)
        claimed = first.claim_checkpoint("checkpoint-1", "owner-a")
        rejected = second.claim_checkpoint("checkpoint-1", "owner-b")
        reclaimed = second.claim_checkpoint("checkpoint-1", "owner-b", reclaim=True)

        assert loaded == checkpoint
        assert loaded.turn_state == "result_delivered"
        assert loaded.completed_tool_cycles == 1
        assert claimed is not None
        assert claimed.claimed is True
        assert claimed.claim_owner == "owner-a"
        assert rejected is None
        assert reclaimed is not None
        assert reclaimed.claim_owner == "owner-b"

    def test_stale_owner_cannot_overwrite_or_release_reclaimed_checkpoint(
        self, tmp_path: Path
    ) -> None:
        state_path = tmp_path / "daemon-status.json"
        first = JsonDaemonRuntimeStateStore(state_path)
        second = JsonDaemonRuntimeStateStore(state_path)
        checkpoint = ReviewCheckpoint(
            checkpoint_id="checkpoint-1",
            repository="owner/repo",
            pr_number=1,
            head_sha="sha",
            review_session="session-1",
            review_start_time=1.0,
            active_elapsed_seconds=2.0,
            segment_start_time=3.0,
            threshold_seconds=600,
            next_resume_cycle=2,
        )

        first.save_checkpoint(checkpoint)
        claimed = first.claim_checkpoint("checkpoint-1", "owner-a")
        assert claimed is not None
        reclaimed = second.claim_checkpoint("checkpoint-1", "owner-b", reclaim=True)
        assert reclaimed is not None

        stale = replace(
            reclaimed,
            current_turn=99,
            claim_owner="owner-a",
        )
        with pytest.raises(ReviewCheckpointClaimLostError):
            first.save_checkpoint(stale, "owner-a")
        first.release_checkpoint("checkpoint-1", "owner-a")
        first.clear_checkpoint("owner/repo", 1, "sha", "owner-a")

        current = second.read_checkpoint("owner/repo", 1)
        assert current is not None
        assert current.current_turn == reclaimed.current_turn
        assert current.claimed is True
        assert current.claim_owner == "owner-b"


    def test_clear_keeps_review_checkpoint(self, tmp_path: Path) -> None:
        state_path = tmp_path / "daemon-status.json"
        store = JsonDaemonRuntimeStateStore(state_path)
        checkpoint = ReviewCheckpoint(
            checkpoint_id="checkpoint-1",
            repository="owner/repo",
            pr_number=1,
            head_sha="sha",
            review_session="session-1",
            review_start_time=1.0,
            active_elapsed_seconds=2.0,
            segment_start_time=3.0,
            threshold_seconds=600,
            next_resume_cycle=2,
        )
        store.save_checkpoint(checkpoint)

        store.clear()

        assert store.read_checkpoint("owner/repo", 1) == checkpoint

    def test_clear_removes_status_file(self, tmp_path: Path) -> None:
        state_path = tmp_path / "daemon-status.json"
        store = JsonDaemonRuntimeStateStore(state_path)
        status = DaemonRuntimeStatus(
            pid=12345,
            daemon_mode=True,
            state=DaemonState.IDLE,
            updated_at="2026-11-09T18:00:00Z",
            poll_interval_seconds=600,
            allowed_repositories=(),
        )
        store.record_status(status)
        assert state_path.exists()

        store.clear()

        assert not state_path.exists()
        assert store.read_status() is None
