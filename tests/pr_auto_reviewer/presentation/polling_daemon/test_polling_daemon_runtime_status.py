from __future__ import annotations

import logging
from pathlib import Path
from threading import Event, Thread
from unittest.mock import MagicMock, patch

import pytest

from pr_auto_reviewer.application.dtos.requests.show_status_request import (
    ShowStatusRequest,
)
from pr_auto_reviewer.application.dtos.responses.review_pull_request_response import (
    ReviewPullRequestResponse,
)
from pr_auto_reviewer.application.services.show_status_service import ShowStatusService
from pr_auto_reviewer.domain.entities.pull_request import PullRequest
from pr_auto_reviewer.domain.exceptions.llm_unavailable_error import (
    LlmUnavailableError,
)
from pr_auto_reviewer.domain.exceptions.repository_fetch_error import (
    RepositoryFetchError,
)
from pr_auto_reviewer.domain.exceptions.review_budget_exhausted_error import (
    ReviewBudgetExhaustedError,
)
from pr_auto_reviewer.domain.exceptions.review_verdict_error import (
    ReviewVerdictError,
)
from pr_auto_reviewer.domain.value_objects.commit_sha import CommitSha
from pr_auto_reviewer.domain.value_objects.daemon_runtime_status import (
    DaemonRuntimeStatus,
)
from pr_auto_reviewer.domain.value_objects.daemon_state import DaemonState
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId
from pr_auto_reviewer.domain.value_objects.review_pause_outcome import (
    ReviewPauseOutcome,
)
from pr_auto_reviewer.infrastructure.config.config_dataclass import Config
from pr_auto_reviewer.infrastructure.persistence.json_daemon_runtime_state_store import (
    JsonDaemonRuntimeStateStore,
)
from pr_auto_reviewer.presentation.polling_daemon import (
    PollingDaemon,
    PollingDaemonConfig,
)
from pr_auto_reviewer.presentation.ports import (
    OpenPullRequest,
    RepoInfo,
)
from pr_auto_reviewer.presentation.tui.status_snapshot_mapper import (
    StatusSnapshotMapper,
)
from pr_auto_reviewer.presentation.tui.status_text_formatter import StatusTextFormatter


class FixedProcessLiveness:
    def is_alive(self, pid: int) -> bool:
        _ = pid
        return True


class TestPollingDaemonRuntimeStatus:
    """Verifies PollingDaemon writes runtime status and handles config reload."""

    def test_active_review_status_is_visible_while_review_is_running(self) -> None:
        state_port = MagicMock()
        entered = Event()
        release = Event()
        config = PollingDaemonConfig(
            poll_interval_seconds=300,
            repos_filter=None,
            run_once=True,
            repos_allow_list=("owner/repo",),
        )
        repo_lister = MagicMock()
        repo_lister.list_repos.return_value = []
        pr_lister = MagicMock()
        pr_lister.list_recent.return_value = []
        pr_lister.list_open.return_value = [
            OpenPullRequest(
                pr_id=PullRequestId("owner/repo", 42),
                head_sha=CommitSha("abc1234"),
                title="PR Title",
                description="PR Description",
            ),
        ]

        def execute(_request: object) -> ReviewPullRequestResponse:
            entered.set()
            assert release.wait(timeout=5)
            return ReviewPullRequestResponse(reviewed=True, duration_seconds=1.0)

        review_service = MagicMock()
        review_service.execute.side_effect = execute
        daemon = PollingDaemon(
            config,
            repo_lister,
            pr_lister,
            review_service,
            runtime_state=state_port,
        )
        worker = Thread(target=daemon.start)
        worker.start()

        assert entered.wait(timeout=5)
        statuses = [call.args[0] for call in state_port.record_status.call_args_list]
        reviewing = [
            status for status in statuses if status.state == DaemonState.REVIEWING
        ]
        assert reviewing
        assert reviewing[-1].current_review is not None
        assert reviewing[-1].current_review.pr_number == 42
        assert reviewing[-1].current_cycle == 1

        release.set()
        worker.join(timeout=5)
        assert not worker.is_alive()

    def test_daemon_records_idle_and_stopped_status(self) -> None:
        state_port = MagicMock()
        config = PollingDaemonConfig(
            poll_interval_seconds=300,
            repos_filter=None,
            run_once=False,
            repos_allow_list=("owner/repo",),
        )
        repo_lister = MagicMock()
        pr_lister = MagicMock()
        pr_lister.list_recent.return_value = []
        pr_lister.list_open.return_value = []
        review_service = MagicMock()

        daemon = PollingDaemon(
            config,
            repo_lister,
            pr_lister,
            review_service,
            runtime_state=state_port,
        )
        with patch("time.sleep", side_effect=KeyboardInterrupt):
            daemon.start()

        assert state_port.record_status.called
        recorded = state_port.record_status.call_args_list[0][0][0]
        assert recorded.daemon_mode is True
        assert recorded.poll_interval_seconds == 300
        assert recorded.allowed_repositories == ("owner/repo",)

    def test_daemon_reloads_config_when_sha_changes(self) -> None:
        state_port = MagicMock()
        reloader = MagicMock()
        new_config = Config(
            env="production",
            poll_interval=120,
            repos_allow_list=("new/repo",),
        )
        reloader.check_for_reload.return_value = new_config
        config = PollingDaemonConfig(
            poll_interval_seconds=300,
            repos_filter=None,
            run_once=True,
            repos_allow_list=("old/repo",),
        )
        repo_lister = MagicMock()
        repo_lister.list_repos.return_value = []
        pr_lister = MagicMock()
        review_service = MagicMock()

        daemon = PollingDaemon(
            config,
            repo_lister,
            pr_lister,
            review_service,
            runtime_state=state_port,
            config_reloader=reloader,
        )
        daemon.start()

        statuses = [call[0][0] for call in state_port.record_status.call_args_list]
        reloaded = [s for s in statuses if s.poll_interval_seconds == 120]
        assert reloader.check_for_reload.called
        assert len(reloaded) >= 1
        assert reloaded[0].allowed_repositories == ("new/repo",)

    def test_daemon_refreshes_allow_list_at_start_of_each_interaction(self) -> None:
        state_port = MagicMock()
        reloader = MagicMock()
        reloader.check_for_reload.return_value = Config(
            env="production",
            poll_interval=240,
            repos_allow_list=("new/repo",),
        )
        config = PollingDaemonConfig(
            poll_interval_seconds=300,
            repos_filter=None,
            run_once=True,
            repos_allow_list=("old/repo",),
        )
        repo_lister = MagicMock()
        pr_lister = MagicMock()
        review_service = MagicMock()

        daemon = PollingDaemon(
            config,
            repo_lister,
            pr_lister,
            review_service,
            runtime_state=state_port,
            config_reloader=reloader,
        )

        daemon._run_cycle()

        assert reloader.check_for_reload.called
        status = state_port.record_status.call_args[0][0]
        assert status.allowed_repositories == ("new/repo",)

    def test_daemon_reads_settings_at_the_start_of_each_loop(self) -> None:
        state_port = MagicMock()
        reloader = MagicMock()
        reloader.check_for_reload.side_effect = [
            Config(env="production", poll_interval=120),
            Config(env="production", poll_interval=240),
        ]
        config = PollingDaemonConfig(
            poll_interval_seconds=300,
            repos_filter=None,
            run_once=False,
            repos_allow_list=(),
        )
        repo_lister = MagicMock()
        repo_lister.list_repos.return_value = []
        pr_lister = MagicMock()
        review_service = MagicMock()

        daemon = PollingDaemon(
            config,
            repo_lister,
            pr_lister,
            review_service,
            runtime_state=state_port,
            config_reloader=reloader,
        )
        with patch("time.sleep", side_effect=[None, KeyboardInterrupt]):
            daemon.start()

        assert reloader.check_for_reload.call_count == 2
        statuses = [call[0][0] for call in state_port.record_status.call_args_list]
        assert any(status.poll_interval_seconds == 240 for status in statuses)

    def test_daemon_records_reviewing_status_during_pr_processing(self) -> None:
        state_port = MagicMock()
        config = PollingDaemonConfig(
            poll_interval_seconds=300,
            repos_filter=None,
            run_once=True,
            repos_allow_list=("owner/repo",),
        )
        repo_lister = MagicMock()
        repo_lister.list_repos.return_value = [
            RepoInfo("owner/repo", "2026-11-09T18:00:00Z"),
        ]
        pr_lister = MagicMock()
        pr_lister.list_recent.return_value = []
        pr_lister.list_open.return_value = [
            OpenPullRequest(
                pr_id=PullRequestId("owner/repo", 42),
                head_sha=CommitSha("abc1234"),
                title="PR Title",
                description="PR Description",
                review_requested=True,
            ),
        ]
        review_service = MagicMock()
        review_service.execute.return_value = ReviewPullRequestResponse(
            reviewed=True,
            duration_seconds=10.0,
        )

        daemon = PollingDaemon(
            config,
            repo_lister,
            pr_lister,
            review_service,
            runtime_state=state_port,
        )
        daemon.start()

        statuses = [call[0][0] for call in state_port.record_status.call_args_list]
        reviewing = [s for s in statuses if s.state == DaemonState.REVIEWING]
        assert len(reviewing) >= 1
        assert reviewing[0].current_review is not None
        assert reviewing[0].current_review.repository == "owner/repo"
        assert reviewing[0].current_review.pr_number == 42
        idle = [s for s in statuses if s.state == DaemonState.IDLE]
        assert idle
        assert idle[-1].current_review is None

    def test_failed_cycle_records_error_while_waiting_for_retry(self) -> None:
        state_port = MagicMock()
        config = PollingDaemonConfig(
            poll_interval_seconds=300,
            repos_filter=None,
            run_once=False,
            repos_allow_list=("forgejo:owner/repo",),
        )
        repo_lister = MagicMock()
        repo_lister.list_repos.return_value = []
        pr_lister = MagicMock()
        pr_lister.list_recent.return_value = []
        pr_lister.list_open.return_value = [
            OpenPullRequest(
                pr_id=PullRequestId("forgejo:owner/repo", 42),
                head_sha=CommitSha("abc1234"),
                title="PR Title",
                description="PR Description",
            ),
        ]
        review_service = MagicMock()
        review_service.execute.side_effect = RepositoryFetchError(
            "repository fetch failed"
        )
        daemon = PollingDaemon(
            config,
            repo_lister,
            pr_lister,
            review_service,
            runtime_state=state_port,
        )
        sleep_entered = Event()
        release_sleep = Event()

        def wait_for_next_cycle(_interval: int) -> None:
            sleep_entered.set()
            assert release_sleep.wait(timeout=5)
            raise KeyboardInterrupt

        worker = Thread(target=daemon.start)
        with patch(
            "pr_auto_reviewer.presentation.polling_daemon.polling_daemon.time.sleep",
            side_effect=wait_for_next_cycle,
        ):
            worker.start()
            try:
                assert sleep_entered.wait(timeout=5)
                assert worker.is_alive()
                statuses = [
                    call.args[0] for call in state_port.record_status.call_args_list
                ]
                errors = [
                    status for status in statuses if status.state == DaemonState.ERROR
                ]
                assert errors
                error_status = errors[-1]
                assert "repository fetch failed" in (error_status.last_error or "")
                assert error_status.current_review is None
                assert error_status.next_cycle_at is not None
            finally:
                release_sleep.set()
                worker.join(timeout=5)

        assert not worker.is_alive()

    def test_logs_skip_reason_for_non_actionable_pr(self, caplog) -> None:
        repository = "forgejo:owner/repo"
        pr_id = PullRequestId(repository, 42)
        head_sha = CommitSha("abc1234")
        open_pr = OpenPullRequest(
            pr_id=pr_id,
            head_sha=head_sha,
            title="PR Title",
        )
        stored = PullRequest(
            id=pr_id,
            title="PR Title",
            head_sha=head_sha,
            reviews=(MagicMock(),),
        )
        state_tracker = MagicMock()
        state_tracker.is_stale.return_value = False
        pr_repository = MagicMock()
        pr_repository.find.return_value = stored
        config = PollingDaemonConfig(
            poll_interval_seconds=300,
            repos_filter=None,
            run_once=True,
        )
        repo_lister = MagicMock()
        repo_lister.list_repos.return_value = [
            RepoInfo(repository, pushed_at="same"),
        ]
        pr_lister = MagicMock()
        pr_lister.list_recent.return_value = []
        pr_lister.list_open.return_value = [open_pr]
        review_service = MagicMock()
        daemon = PollingDaemon(
            config,
            repo_lister,
            pr_lister,
            review_service,
            update_tracker=state_tracker,
            pr_repository=pr_repository,
        )

        caplog.set_level(
            logging.DEBUG,
            logger="pr_auto_reviewer.presentation.polling_daemon.polling_daemon",
        )
        daemon._run_cycle()

        assert not review_service.execute.called
        assert any(
            record.levelno == logging.DEBUG
            and repository in record.message
            and "no new head" in record.message
            and "review-request event" in record.message
            and "dismissed platform review" in record.message
            and "force trigger" in record.message
            for record in caplog.records
        )

    @pytest.mark.parametrize(
        ("error", "expected_message"),
        [
            (RepositoryFetchError(), "RepositoryFetchError"),
            (RuntimeError(), "RuntimeError"),
        ],
    )
    def test_empty_exception_text_records_error_status(
        self,
        error: Exception,
        expected_message: str,
    ) -> None:
        state_port = MagicMock()
        config = PollingDaemonConfig(
            poll_interval_seconds=300,
            repos_filter=None,
            run_once=True,
            repos_allow_list=("owner/repo",),
        )
        repo_lister = MagicMock()
        pr_lister = MagicMock()
        review_service = MagicMock()
        review_service.execute.side_effect = error
        daemon = PollingDaemon(
            config,
            repo_lister,
            pr_lister,
            review_service,
            runtime_state=state_port,
        )

        daemon._process_pr(
            OpenPullRequest(
                pr_id=PullRequestId("owner/repo", 42),
                head_sha=CommitSha("abc1234"),
                title="PR Title",
            )
        )

        statuses = [call.args[0] for call in state_port.record_status.call_args_list]
        error_status = statuses[-1]
        assert error_status.state == DaemonState.ERROR
        assert error_status.last_error == expected_message
        assert error_status.current_review is None

    @pytest.mark.parametrize(
        ("cause_type", "cause_message"),
        [
            (
                ReviewBudgetExhaustedError,
                "phase exceeded max turns (100)",
            ),
            (LlmUnavailableError, "LLM authentication failed"),
        ],
    )
    def test_chained_exception_text_records_underlying_cause(
        self,
        cause_type: type[Exception],
        cause_message: str,
    ) -> None:
        state_port = MagicMock()
        config = PollingDaemonConfig(
            poll_interval_seconds=300,
            repos_filter=None,
            run_once=True,
            repos_allow_list=("owner/repo",),
        )
        repo_lister = MagicMock()
        pr_lister = MagicMock()
        review_service = MagicMock()
        cause = cause_type(cause_message)
        error = ReviewVerdictError(
            "All full-review attempts exhausted without a validated review result."
        )
        error.__cause__ = cause
        review_service.execute.side_effect = error
        daemon = PollingDaemon(
            config,
            repo_lister,
            pr_lister,
            review_service,
            runtime_state=state_port,
        )

        daemon._process_pr(
            OpenPullRequest(
                pr_id=PullRequestId("owner/repo", 42),
                head_sha=CommitSha("abc1234"),
                title="PR Title",
            )
        )

        error_status = state_port.record_status.call_args_list[-1].args[0]
        assert error_status.last_error == (
            "Review for forgejo:owner/repo#42 at head abc1234 failed: "
            "ReviewVerdictError: All full-review attempts exhausted without a "
            "validated review result.; caused by "
            f"{cause_type.__name__}: {cause_message}"
        )

    def test_exception_text_uses_type_names_and_stops_cycles(self) -> None:
        outer = ReviewVerdictError("inconclusive")
        inner = RuntimeError()
        outer.__cause__ = inner
        inner.__cause__ = outer

        assert PollingDaemon._exception_message(outer) == (
            "ReviewVerdictError: inconclusive; caused by RuntimeError"
        )

    def test_logs_platform_qualified_identity_for_unqualified_pr(
        self,
        caplog,
    ) -> None:
        repository = "owner/repo"
        pr_id = PullRequestId(repository, 42)
        head_sha = CommitSha("abc1234")
        open_pr = OpenPullRequest(
            pr_id=pr_id,
            head_sha=head_sha,
            title="PR Title",
        )
        stored = PullRequest(
            id=pr_id,
            title="PR Title",
            head_sha=head_sha,
            reviews=(MagicMock(),),
        )
        state_tracker = MagicMock()
        state_tracker.is_stale.return_value = False
        pr_repository = MagicMock()
        pr_repository.find.return_value = stored
        config = PollingDaemonConfig(
            poll_interval_seconds=300,
            repos_filter=None,
            run_once=True,
            platforms=("forgejo",),
        )
        repo_lister = MagicMock()
        repo_lister.list_repos.return_value = [
            RepoInfo(repository, pushed_at="same"),
        ]
        pr_lister = MagicMock()
        pr_lister.list_recent.return_value = []
        pr_lister.list_open.return_value = [open_pr]
        review_service = MagicMock()
        daemon = PollingDaemon(
            config,
            repo_lister,
            pr_lister,
            review_service,
            update_tracker=state_tracker,
            pr_repository=pr_repository,
        )

        caplog.set_level(
            logging.DEBUG,
            logger="pr_auto_reviewer.presentation.polling_daemon.polling_daemon",
        )
        daemon._run_cycle()

        assert any(
            "forgejo:owner/repo#42" in record.message
            and "no new head" in record.message
            for record in caplog.records
        )

    def test_paused_daemon_status_round_trips_through_status_service_and_formatter(
        self,
        tmp_path: Path,
    ) -> None:
        runtime_state = JsonDaemonRuntimeStateStore(tmp_path / "daemon-status.json")
        config = PollingDaemonConfig(
            poll_interval_seconds=10,
            repos_filter=None,
            run_once=True,
        )
        open_pr = OpenPullRequest(
            pr_id=PullRequestId("owner/repo", 42),
            head_sha=CommitSha("abc1234"),
            title="PR Title",
        )
        review_service = MagicMock()
        review_service.execute.return_value = ReviewPullRequestResponse(
            reviewed=False,
            duration_seconds=21.5,
            pause=ReviewPauseOutcome(
                repository="owner/repo",
                pr_number=42,
                head_sha="abc1234",
                review_start_time="2026-12-16T00:00:00+00:00",
                elapsed_seconds=21.5,
                poll_interval_seconds=10,
                threshold_seconds=20,
                pause_reason="review_threshold_exceeded",
                phase_name="verification",
                phase_index=2,
                completed_turn=4,
                checkpoint_id="checkpoint",
                checkpoint_state="saved",
                next_resume_cycle=3,
            ),
        )
        daemon = PollingDaemon(
            config=config,
            repo_lister=MagicMock(),
            pr_lister=MagicMock(),
            review_service=review_service,
            runtime_state=runtime_state,
        )
        daemon._current_cycle = 2

        daemon._process_pr(open_pr)

        service = ShowStatusService(
            runtime_state=runtime_state,
            process_liveness=FixedProcessLiveness(),
            allowed_repositories=("owner/repo",),
            poll_interval_seconds=10,
        )
        snapshot = StatusSnapshotMapper().from_payload(
            service.execute(ShowStatusRequest()).snapshot
        )
        output = StatusTextFormatter().format(snapshot)

        assert snapshot.runtime_status is not None
        assert snapshot.runtime_status.current_review is not None
        assert snapshot.runtime_status.current_review.repository == "owner/repo"
        assert snapshot.runtime_status.current_review.pr_number == 42
        assert snapshot.runtime_status.review_elapsed_seconds == 21.5
        assert snapshot.runtime_status.review_threshold_seconds == 20
        assert snapshot.runtime_status.next_resume_cycle == 3
        assert "Active Review: owner/repo #42" in output
        assert "Status: PAUSED" in output
        assert "Elapsed: 21.5s" in output
        assert "Threshold: 20s" in output
        assert "Checkpoint: verification/2 turn 4" in output
        assert "Next resume cycle: 3" in output

    def test_successful_ordinary_overrun_clears_timing_telemetry_without_checkpoint(
        self,
        tmp_path: Path,
    ) -> None:
        runtime_state = JsonDaemonRuntimeStateStore(tmp_path / "daemon-status.json")
        config = PollingDaemonConfig(
            poll_interval_seconds=10,
            repos_filter=None,
            run_once=True,
        )
        review_service = MagicMock()
        review_service.execute.return_value = ReviewPullRequestResponse(
            reviewed=True,
            duration_seconds=11.0,
        )
        daemon = PollingDaemon(
            config=config,
            repo_lister=MagicMock(),
            pr_lister=MagicMock(),
            review_service=review_service,
            runtime_state=runtime_state,
        )

        daemon._process_pr(
            OpenPullRequest(
                pr_id=PullRequestId("owner/repo", 42),
                head_sha=CommitSha("abc1234"),
                title="PR Title",
            )
        )

        status = runtime_state.read_status()
        assert status is not None
        assert status.review_elapsed_seconds is None
        assert status.cycle_overrun is True
        assert status.pause_reason is None

    def test_paused_identity_survives_next_cycle_status_boundary(
        self,
        tmp_path: Path,
    ) -> None:
        runtime_state = JsonDaemonRuntimeStateStore(tmp_path / "daemon-status.json")
        config = PollingDaemonConfig(
            poll_interval_seconds=1,
            repos_filter=None,
            run_once=False,
        )
        open_pr = OpenPullRequest(
            pr_id=PullRequestId("owner/repo", 42),
            head_sha=CommitSha("abc1234"),
            title="PR Title",
        )
        repo_lister = MagicMock()
        repo_lister.list_repos.return_value = [RepoInfo("owner/repo")]
        pr_lister = MagicMock()
        pr_lister.list_recent.return_value = []
        pr_lister.list_open.side_effect = [[open_pr], []]
        review_service = MagicMock()
        review_service.execute.return_value = ReviewPullRequestResponse(
            reviewed=False,
            duration_seconds=2.5,
            pause=ReviewPauseOutcome(
                repository="owner/repo",
                pr_number=42,
                head_sha="abc1234",
                review_start_time="2026-12-16T00:00:00+00:00",
                elapsed_seconds=2.5,
                poll_interval_seconds=1,
                threshold_seconds=2,
                pause_reason="review_threshold_exceeded",
                phase_name="verification",
                phase_index=2,
                completed_turn=4,
                checkpoint_id="checkpoint",
                checkpoint_state="saved",
                next_resume_cycle=2,
            ),
        )
        status_service = ShowStatusService(
            runtime_state=runtime_state,
            process_liveness=FixedProcessLiveness(),
            allowed_repositories=("owner/repo",),
            poll_interval_seconds=1,
        )
        sleep_calls = [0]
        waiting_statuses: list[DaemonRuntimeStatus] = []
        waiting_outputs: list[str] = []

        def sleeper(_delay: float) -> None:
            sleep_calls[0] += 1
            if sleep_calls[0] != 2:
                return
            status = runtime_state.read_status()
            assert status is not None
            waiting_statuses.append(status)
            snapshot = StatusSnapshotMapper().from_payload(
                status_service.execute(ShowStatusRequest()).snapshot
            )
            waiting_outputs.append(StatusTextFormatter().format(snapshot))
            raise KeyboardInterrupt

        daemon = PollingDaemon(
            config=config,
            repo_lister=repo_lister,
            pr_lister=pr_lister,
            review_service=review_service,
            runtime_state=runtime_state,
            sleeper=sleeper,
            monotonic=lambda: 0.0,
        )

        daemon.start()

        assert len(waiting_statuses) == 1
        status = waiting_statuses[0]
        assert status.state == DaemonState.IDLE
        assert status.current_review is not None
        assert status.current_review.repository == "owner/repo"
        assert status.current_review.pr_number == 42
        assert status.current_review.head_sha == "abc1234"
        assert waiting_outputs
        output = waiting_outputs[0]
        assert "Status: PAUSED" in output
        assert "Active Review: owner/repo #42" in output
        assert "abc1234"[:7] in output
