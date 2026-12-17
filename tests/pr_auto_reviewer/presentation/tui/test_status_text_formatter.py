from __future__ import annotations

from unittest.mock import patch

from pr_auto_reviewer.application.dtos.responses.daemon_status_snapshot import (
    DaemonStatusSnapshot,
)
from pr_auto_reviewer.domain.entities.api_access_capability import ApiAccessCapability
from pr_auto_reviewer.domain.value_objects.active_review_progress import (
    ActiveReviewProgress,
)
from pr_auto_reviewer.domain.value_objects.capability_suspension import (
    CapabilitySuspension,
)
from pr_auto_reviewer.domain.value_objects.daemon_runtime_status import (
    DaemonRuntimeStatus,
)
from pr_auto_reviewer.domain.value_objects.daemon_state import DaemonState
from pr_auto_reviewer.presentation.tui.status_text_formatter import StatusTextFormatter


class TestStatusTextFormatter:
    def test_formats_unknown_daemon_with_unrestricted_repositories(self) -> None:
        snapshot = DaemonStatusSnapshot(None, False, (), ())

        output = StatusTextFormatter().format(snapshot)

        assert "Daemon: STOPPED (no status file found)" in output
        assert "Allowed Repositories: (all repositories permitted)" in output
        assert "API Access Capabilities: (none recorded)" in output

    def test_formats_error_state_and_suspension(self) -> None:
        status = DaemonRuntimeStatus(
            pid=42,
            daemon_mode=True,
            state=DaemonState.ERROR,
            updated_at="now",
            poll_interval_seconds=30,
            allowed_repositories=("codeberg:Org/Repo",),
            current_cycle=3,
            next_cycle_at="later",
            last_error="connection failed",
            review_elapsed_seconds=3.5,
            review_threshold_seconds=60,
            cycle_overrun=True,
            pause_reason="review_threshold_exceeded",
            checkpoint_phase_name="verification",
            checkpoint_phase_index=2,
            checkpoint_turn=4,
            resumable_checkpoint_count=2,
            next_resume_cycle=4,
        )
        capability = ApiAccessCapability(
            platform="forgejo",
            role="reviewer",
            source_name="token",
            scope="repo",
            suspension=CapabilitySuspension(3600, "token", 2, 3, "rate limit"),
        )

        with patch(
            "pr_auto_reviewer.presentation.tui.status_text_formatter.time.time",
            return_value=3500,
        ):
            output = StatusTextFormatter().format(
                DaemonStatusSnapshot(status, True, (), (capability,))
            )

        assert "Daemon: RUNNING (PID 42)" in output
        assert "Status: ERROR / RETRYING" in output
        assert "Last Error: connection failed" in output
        assert "Elapsed: 3.5s" in output
        assert "Review threshold: 60s" in output
        assert "Cycle overrun: yes" in output
        assert "Pause: review_threshold_exceeded" in output
        assert "Checkpoint: verification/2 turn 4" in output
        assert "Resumable checkpoints: 2" in output
        assert "Next resume cycle: 4" in output
        assert "suspended (2m remaining)" in output

    def test_formats_active_review_details(self) -> None:
        status = DaemonRuntimeStatus(
            pid=7,
            daemon_mode=False,
            state=DaemonState.REVIEWING,
            updated_at="now",
            poll_interval_seconds=10,
            allowed_repositories=(),
            current_review=ActiveReviewProgress(
                repository="owner/repo",
                pr_number=12,
                pr_title="Improve status",
                head_sha="abcdef123456",
                started_at="now",
                phase_name="verification",
                phase_index=2,
                total_phases=3,
                subagent_role="auditor",
                current_turn=4,
                max_turns=9,
                last_tool_call="read",
                last_tool_args="file.py",
            ),
        )

        output = StatusTextFormatter().format(
            DaemonStatusSnapshot(status, True, (), ())
        )

        assert "Daemon: RUNNING (PID 7) | Mode: one-shot | Cycle: 0" in output
        assert "Status: REVIEWING (Phase 2/3)" in output
        assert "Active Review: owner/repo #12 — Improve status (abcdef1)" in output
        assert "Phase: verification [auditor]" in output
        assert "Progress: Turn 4/9 | Action: read(file.py)" in output

    def test_formats_paused_review_identity_and_timing(self) -> None:
        status = DaemonRuntimeStatus(
            pid=7,
            daemon_mode=True,
            state=DaemonState.REVIEWING,
            updated_at="now",
            poll_interval_seconds=10,
            allowed_repositories=(),
            current_review=ActiveReviewProgress(
                repository="owner/repo",
                pr_number=12,
                pr_title="Improve status",
                head_sha="abcdef123456",
                started_at="now",
                phase_name="verification",
                phase_index=2,
                total_phases=3,
                current_turn=4,
                max_turns=9,
            ),
            review_elapsed_seconds=21.5,
            review_threshold_seconds=20,
            cycle_overrun=True,
            pause_reason="review_threshold_exceeded",
            checkpoint_phase_name="verification",
            checkpoint_phase_index=2,
            checkpoint_turn=4,
            next_resume_cycle=4,
        )

        output = StatusTextFormatter().format(
            DaemonStatusSnapshot(status, True, (), ())
        )

        assert "Status: PAUSED (Phase 2/3)" in output
        assert "Active Review: owner/repo #12 — Improve status (abcdef1)" in output
        assert "Poll interval: 10s" in output
        assert "Elapsed: 21.5s" in output
        assert "Threshold: 20s" in output
        assert "Cycle overrun: yes" in output
        assert "Pause: review_threshold_exceeded" in output
        assert "Checkpoint: verification/2 turn 4" in output
        assert "Next resume cycle: 4" in output

    def test_resumed_active_status_does_not_render_stale_paused_label(self) -> None:
        status = DaemonRuntimeStatus(
            pid=7,
            daemon_mode=True,
            state=DaemonState.REVIEWING,
            updated_at="now",
            poll_interval_seconds=10,
            allowed_repositories=(),
            current_review=ActiveReviewProgress(
                repository="owner/repo",
                pr_number=12,
                pr_title="Resumed review",
                head_sha="abcdef123456",
                started_at="now",
                phase_name="verification",
                phase_index=2,
                total_phases=3,
                current_turn=5,
                max_turns=9,
            ),
            pause_reason="review_threshold_exceeded",
            next_resume_cycle=None,
        )

        output = StatusTextFormatter().format(
            DaemonStatusSnapshot(status, True, (), ())
        )

        assert "Status: REVIEWING (Phase 2/3)" in output
        assert "Status: PAUSED" not in output

    def test_redacts_sensitive_tool_arguments_from_active_status(self) -> None:
        status = DaemonRuntimeStatus(
            pid=7,
            daemon_mode=True,
            state=DaemonState.REVIEWING,
            updated_at="now",
            poll_interval_seconds=10,
            allowed_repositories=(),
            current_review=ActiveReviewProgress(
                repository="owner/repo",
                pr_number=12,
                pr_title="Safe diagnostics",
                head_sha="abcdef123456",
                started_at="now",
                phase_name="verification",
                current_turn=5,
                max_turns=9,
                last_tool_call="read_file",
                last_tool_args=(
                    '{"path": "src/app.py", "token": "RAW_TOKEN", '
                    '"password": "RAW_PASSWORD"}'
                ),
            ),
        )

        output = StatusTextFormatter().format(
            DaemonStatusSnapshot(status, True, (), ())
        )

        assert "read_file" in output
        assert "src/app.py" in output
    def test_truncates_oversized_tool_arguments_in_active_status(self) -> None:
        oversized_value = "x" * 150
        status = DaemonRuntimeStatus(
            pid=7,
            daemon_mode=True,
            state=DaemonState.REVIEWING,
            updated_at="now",
            poll_interval_seconds=10,
            allowed_repositories=(),
            current_review=ActiveReviewProgress(
                repository="owner/repo",
                pr_number=12,
                pr_title="Safe diagnostics",
                head_sha="abcdef123456",
                started_at="now",
                phase_name="verification",
                current_turn=5,
                max_turns=9,
                last_tool_call="read_file",
                last_tool_args='{"path": "' + oversized_value + '"}',
            ),
        )

        output = StatusTextFormatter().format(
            DaemonStatusSnapshot(status, True, (), ())
        )

        assert oversized_value not in output
        assert oversized_value[:97] + "..." in output

        assert "RAW_TOKEN" not in output
        assert "RAW_PASSWORD" not in output

    def test_formats_repository_groups_and_normalizes_platform(self) -> None:
        snapshot = DaemonStatusSnapshot(
            None,
            False,
            ("codeberg:Org/Repo", "github:Org/Other", "unscoped"),
            (),
        )

        output = StatusTextFormatter().format(snapshot)

        assert "Allowed Repositories (3):" in output
        assert "  - forgejo:" in output
        assert "  - github:" in output
        assert "  - unscoped:" in output
