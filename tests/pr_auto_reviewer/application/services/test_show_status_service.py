from __future__ import annotations

import time

from pr_auto_reviewer.application.dtos.requests.show_status_request import (
    ShowStatusRequest,
)
from pr_auto_reviewer.application.services.show_status_service import (
    ShowStatusService,
)
from pr_auto_reviewer.domain.entities.api_access_capability import (
    ApiAccessCapability,
)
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
from pr_auto_reviewer.domain.value_objects.review_checkpoint import ReviewCheckpoint
from pr_auto_reviewer.presentation.tui.status_snapshot_mapper import (
    StatusSnapshotMapper,
)
from pr_auto_reviewer.presentation.tui.status_text_formatter import StatusTextFormatter


class CapabilityQuery:
    def __init__(self, capabilities: tuple[ApiAccessCapability, ...]) -> None:
        self._capabilities = capabilities

    def statuses(self) -> tuple[ApiAccessCapability, ...]:
        return self._capabilities


class FakeProcessLiveness:
    def __init__(
        self,
        alive: bool,
        status: DaemonRuntimeStatus | None = None,
    ) -> None:
        self._alive = alive
        self._status = status

    def is_alive(self, pid: int) -> bool:
        _ = pid
        return self._alive

    def read_status(self) -> DaemonRuntimeStatus | None:
        return self._status

    def record_status(self, status: DaemonRuntimeStatus) -> None:
        self._status = status

    def clear(self) -> None:
        self._status = None

    def save_checkpoint(self, checkpoint: ReviewCheckpoint) -> None:
        _ = checkpoint

    def read_checkpoint(
        self, repository: str, pr_number: int
    ) -> ReviewCheckpoint | None:
        _ = repository, pr_number
        return None

    def claim_checkpoint(
        self,
        repository: str,
        pr_number: int,
        head_sha: str,
        claimant_pid: int,
        cycle: int,
    ) -> ReviewCheckpoint | None:
        _ = repository, pr_number, head_sha, claimant_pid, cycle
        return None

    def clear_checkpoint(self, repository: str, pr_number: int, head_sha: str) -> None:
        _ = repository, pr_number, head_sha

    def release_checkpoint(
        self,
        repository: str,
        pr_number: int,
        head_sha: str,
        claimant_pid: int,
    ) -> None:
        _ = repository, pr_number, head_sha, claimant_pid

    def list_checkpoints(self) -> tuple[ReviewCheckpoint, ...]:
        return ()


class TestShowStatusService:
    def test_shows_suspended_api_capability_without_secret_value(self) -> None:
        state_port = FakeProcessLiveness(False)
        capability = ApiAccessCapability(
            platform="github",
            role="reviewer",
            source_name="GITHUB_TOKEN_acme_REVIEWER",
            scope="acme/widgets",
            suspension=CapabilitySuspension(
                suspended_until=time.time() + 3_600,
                resource="core",
                remaining=0,
                limit=5_000,
                reason="rate_limit_exhausted",
            ),
        )
        additional_capability = ApiAccessCapability(
            platform="forgejo",
            role="manager",
            source_name="FORGEJO_MANAGER_TOKEN",
            scope="gbrennon/example",
        )
        service = ShowStatusService(
            runtime_state=state_port,
            process_liveness=FakeProcessLiveness(False),
            allowed_repositories=(),
            capability_query=CapabilityQuery((capability, additional_capability)),
        )

        response = service.execute(ShowStatusRequest())
        output = StatusTextFormatter().format(
            StatusSnapshotMapper().from_payload(response.snapshot)
        )

        assert "API Access Capabilities" in output
        assert "GITHUB_TOKEN_acme_REVIEWER" in output
        assert "\\n" not in output
        assert "  - forgejo:" in output
        assert "    - manager / FORGEJO_MANAGER_TOKEN:" in output
        assert "available" not in output
        assert "      - gbrennon/example" in output
        assert (
            "    - reviewer / GITHUB_TOKEN_acme_REVIEWER: suspended (1h 00m remaining)"
            in output
        )
        assert "      - acme/widgets" in output
        assert "rate-limit-secret" not in output

    def test_shows_idle_waiting_status(self) -> None:
        state_port = FakeProcessLiveness(
            True,
            DaemonRuntimeStatus(
                pid=1234,
                daemon_mode=True,
                state=DaemonState.IDLE,
                updated_at="2026-11-09T18:00:00Z",
                poll_interval_seconds=600,
                allowed_repositories=("owner/repo-a", "owner/repo-b"),
                current_cycle=3,
                next_cycle_at="2026-11-09T18:10:00Z",
            ),
        )
        service = ShowStatusService(
            runtime_state=state_port,
            process_liveness=FakeProcessLiveness(True),
            allowed_repositories=("owner/repo-a", "owner/repo-b"),
        )

        output = StatusTextFormatter().format(
            StatusSnapshotMapper().from_payload(
                service.execute(ShowStatusRequest()).snapshot
            )
        )

        assert "Daemon: RUNNING (PID 1234)" in output
        assert "Status: IDLE / WAITING" in output
        assert "  - unscoped:\n    - owner:\n      - repo-a\n      - repo-b" in output
        assert "Next cycle" in output

    def test_uses_injected_poll_interval_over_stale_runtime_value(self) -> None:
        state_port = FakeProcessLiveness(
            True,
            DaemonRuntimeStatus(
                pid=1234,
                daemon_mode=True,
                state=DaemonState.IDLE,
                updated_at="2026-11-09T18:00:00Z",
                poll_interval_seconds=10,
                allowed_repositories=(),
                review_threshold_seconds=20,
            ),
        )
        service = ShowStatusService(
            runtime_state=state_port,
            process_liveness=FakeProcessLiveness(True),
            allowed_repositories=(),
            poll_interval_seconds=600,
        )

        response = service.execute(ShowStatusRequest())

        snapshot = StatusSnapshotMapper().from_payload(response.snapshot)
        assert snapshot.runtime_status is not None
        assert snapshot.runtime_status.poll_interval_seconds == 600
        assert snapshot.runtime_status.review_threshold_seconds == 1200
        assert "Poll interval: 600s" in StatusTextFormatter().format(snapshot)

    def test_groups_allowed_repositories_by_platform_and_organization(self) -> None:
        state_port = FakeProcessLiveness(False)
        service = ShowStatusService(
            runtime_state=state_port,
            process_liveness=FakeProcessLiveness(False),
            allowed_repositories=(
                "forgejo:gbrennon/ephact",
                "github:forging-blocks-org/forging-blocks",
                "forgejo:gbrennon/LocalNar",
            ),
        )

        output = StatusTextFormatter().format(
            StatusSnapshotMapper().from_payload(
                service.execute(ShowStatusRequest()).snapshot
            )
        )

        assert "Allowed Repositories (3):\n  - forgejo:" in output
        assert "    - gbrennon:\n      - ephact\n      - LocalNar" in output
        assert (
            "  - github:\n    - forging-blocks-org:\n      - forging-blocks" in output
        )

    def test_normalizes_codeberg_and_deduplicates_repository_count(self) -> None:
        state_port = FakeProcessLiveness(False)
        service = ShowStatusService(
            runtime_state=state_port,
            process_liveness=FakeProcessLiveness(False),
            allowed_repositories=(
                "codeberg:gbrennon/ephact",
                "forgejo:gbrennon/ephact",
            ),
        )

        output = StatusTextFormatter().format(
            StatusSnapshotMapper().from_payload(
                service.execute(ShowStatusRequest()).snapshot
            )
        )

        assert "Allowed Repositories (1):" in output
        assert "  - forgejo:" in output
        assert "      - ephact" in output
        assert "  - codeberg:" not in output

    def test_shows_reviewing_status_with_phase_and_subagent(self) -> None:
        state_port = FakeProcessLiveness(True)
        review = ActiveReviewProgress(
            repository="gbrennon/pr-auto-reviewer",
            pr_number=199,
            pr_title="Fix binary file decode error",
            head_sha="c9bec34",
            started_at="2026-11-09T18:05:00Z",
            phase_name="Bug Hunt — Diff",
            phase_index=1,
            total_phases=3,
            subagent_role="engineer",
            current_turn=3,
            max_turns=11,
            last_tool_call="read_file",
            last_tool_args="src/main.py",
        )
        state_port.record_status(
            DaemonRuntimeStatus(
                pid=1234,
                daemon_mode=True,
                state=DaemonState.REVIEWING,
                updated_at="2026-11-09T18:06:00Z",
                poll_interval_seconds=600,
                allowed_repositories=("gbrennon/pr-auto-reviewer",),
                current_cycle=1,
                current_review=review,
            )
        )
        service = ShowStatusService(
            runtime_state=state_port,
            process_liveness=FakeProcessLiveness(True),
            allowed_repositories=("gbrennon/pr-auto-reviewer",),
        )

        output = StatusTextFormatter().format(
            StatusSnapshotMapper().from_payload(
                service.execute(ShowStatusRequest()).snapshot
            )
        )

        assert "Status: REVIEWING (Phase 1/3)" in output
        assert "gbrennon/pr-auto-reviewer #199" in output
        assert "Phase: Bug Hunt — Diff [engineer]" in output
        assert "Turn 3/11" in output
        assert "read_file(src/main.py)" in output

    def test_shows_stopped_when_pid_not_alive(self) -> None:
        state_port = FakeProcessLiveness(
            False,
            DaemonRuntimeStatus(
                pid=999999,
                daemon_mode=True,
                state=DaemonState.IDLE,
                updated_at="2026-11-09T18:00:00Z",
                poll_interval_seconds=600,
                allowed_repositories=(),
            ),
        )
        service = ShowStatusService(
            runtime_state=state_port,
            process_liveness=FakeProcessLiveness(False),
            allowed_repositories=(),
        )

        output = StatusTextFormatter().format(
            StatusSnapshotMapper().from_payload(
                service.execute(ShowStatusRequest()).snapshot
            )
        )

        assert "Daemon: STOPPED" in output

    def test_shows_error_information_when_present(self) -> None:
        state_port = FakeProcessLiveness(
            True,
            DaemonRuntimeStatus(
                pid=1234,
                daemon_mode=True,
                state=DaemonState.ERROR,
                updated_at="2026-11-09T18:00:00Z",
                poll_interval_seconds=600,
                allowed_repositories=(),
                last_error="LLM host unreachable",
                last_error_at="2026-11-09T18:00:00Z",
            ),
        )
        service = ShowStatusService(
            runtime_state=state_port,
            process_liveness=FakeProcessLiveness(True),
            allowed_repositories=(),
        )

        output = StatusTextFormatter().format(
            StatusSnapshotMapper().from_payload(
                service.execute(ShowStatusRequest()).snapshot
            )
        )

        assert "Status: ERROR / RETRYING" in output
        assert "Status: IDLE / WAITING" not in output
        assert "Last Error: LLM host unreachable" in output

    def test_returns_lossless_primitive_snapshot_payload(self) -> None:
        status = DaemonRuntimeStatus(
            pid=1234,
            daemon_mode=True,
            state=DaemonState.REVIEWING,
            updated_at="2026-11-09T18:00:00Z",
            poll_interval_seconds=60,
            allowed_repositories=("owner/repo",),
            current_cycle=2,
            next_cycle_at="2026-11-09T18:05:00Z",
            current_review=ActiveReviewProgress(
                repository="owner/repo",
                pr_number=7,
                pr_title="Improve status",
                head_sha="abc123",
                started_at="2026-11-09T18:01:00Z",
                phase_name="inspect",
                phase_index=1,
                total_phases=2,
                subagent_role="reviewer",
                current_turn=3,
                max_turns=10,
                last_tool_call="read_file",
                last_tool_args="src/main.py",
            ),
            last_error="previous failure",
            last_error_at="2026-11-09T17:00:00Z",
        )
        capability = ApiAccessCapability(
            platform="github",
            role="reviewer",
            source_name="GITHUB_TOKEN",
            scope="owner/repo",
            suspension=CapabilitySuspension(
                suspended_until=123.5,
                resource="core",
                remaining=2,
                limit=5,
                reason="rate_limit_exhausted",
            ),
        )
        service = ShowStatusService(
            runtime_state=FakeProcessLiveness(True, status),
            process_liveness=FakeProcessLiveness(True),
            allowed_repositories=("owner/repo",),
            capability_query=CapabilityQuery((capability,)),
        )

        payload = service.execute(ShowStatusRequest()).snapshot

        assert payload == {
            "runtime_status": {
                "pid": 1234,
                "daemon_mode": True,
                "state": "reviewing",
                "updated_at": "2026-11-09T18:00:00Z",
                "poll_interval_seconds": 60,
                "allowed_repositories": ["owner/repo"],
                "current_cycle": 2,
                "next_cycle_at": "2026-11-09T18:05:00Z",
                "current_review": {
                    "repository": "owner/repo",
                    "pr_number": 7,
                    "pr_title": "Improve status",
                    "head_sha": "abc123",
                    "started_at": "2026-11-09T18:01:00Z",
                    "phase_name": "inspect",
                    "phase_index": 1,
                    "total_phases": 2,
                    "subagent_role": "reviewer",
                    "current_turn": 3,
                    "max_turns": 10,
                    "last_tool_call": "read_file",
                    "last_tool_args": "src/main.py",
                },
                "last_error": "previous failure",
                "last_error_at": "2026-11-09T17:00:00Z",
                "review_elapsed_seconds": None,
                "review_threshold_seconds": None,
                "cycle_overrun": False,
                "pause_reason": None,
                "checkpoint_phase_name": None,
                "checkpoint_phase_index": None,
                "checkpoint_turn": None,
                "resumable_checkpoint_count": 0,
                "next_resume_cycle": None,
            },
            "daemon_alive": True,
            "allowed_repositories": ["owner/repo"],
            "capabilities": [
                {
                    "platform": "github",
                    "role": "reviewer",
                    "source_name": "GITHUB_TOKEN",
                    "scope": "owner/repo",
                    "suspension": {
                        "suspended_until": 123.5,
                        "resource": "core",
                        "remaining": 2,
                        "limit": 5,
                        "reason": "rate_limit_exhausted",
                    },
                }
            ],
        }
