"""Tests for PollingDaemon."""

import logging
import signal
import threading
from unittest.mock import MagicMock, patch

import pytest

from pr_auto_reviewer.application.dtos.requests.process_issue_commands_request import (
    ProcessIssueCommandsRequest,
)
from pr_auto_reviewer.application.dtos.requests.review_pull_request_request import (
    ReviewPullRequestRequest,
)
from pr_auto_reviewer.application.dtos.responses.review_pull_request_response import (
    ReviewPullRequestResponse,
)
from pr_auto_reviewer.application.ports.inbound.process_issue_commands_port import (
    ProcessIssueCommandsPort,
)
from pr_auto_reviewer.application.ports.inbound.review_pull_request_port import (
    ReviewPullRequestPort,
)
from pr_auto_reviewer.application.ports.outbound.pull_request_repository_port import (
    PullRequestRepositoryPort,
)
from pr_auto_reviewer.domain.entities.pull_request import PullRequest
from pr_auto_reviewer.domain.exceptions.repository_fetch_error import (
    RepositoryFetchError,
)
from pr_auto_reviewer.domain.value_objects.comment_id import CommentId
from pr_auto_reviewer.domain.value_objects.commit_sha import CommitSha
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId
from pr_auto_reviewer.domain.value_objects.review_execution_control import (
    ReviewExecutionControl,
)
from pr_auto_reviewer.domain.value_objects.review_execution_preparation import (
    ReviewExecutionPreparation,
)
from pr_auto_reviewer.domain.value_objects.review_pause import ReviewPause
from pr_auto_reviewer.infrastructure.client.remote_host_backoff import (
    RemoteHostBackoff,
)
from pr_auto_reviewer.presentation.polling_daemon import (
    PollingDaemon,
    PollingDaemonConfig,
)
from pr_auto_reviewer.presentation.ports import (
    OpenPullRequest,
    PrListerPort,
    RepoInfo,
    RepoListerPort,
)
from tests.fakes.fake_notifier import FakeNotifier


class RecordingCommandService(ProcessIssueCommandsPort):
    """Records command scans dispatched by the daemon."""

    def __init__(self) -> None:
        self.commands: list[ProcessIssueCommandsRequest] = []

    def execute(self, request: ProcessIssueCommandsRequest) -> None:
        self.commands.append(request)


class PullRequestRepositoryFake(PullRequestRepositoryPort):
    """Stores one pull request aggregate for daemon tests."""

    def __init__(self, pull_request: PullRequest) -> None:
        self.pull_request = pull_request

    def find(self, pr_id: PullRequestId) -> PullRequest | None:
        if pr_id == self.pull_request.id:
            return self.pull_request
        return None
    def claim_comment(
        self, pr_id: PullRequestId, comment_id: CommentId
    ) -> PullRequest | None:
        current = self.find(pr_id)
        if current is None or current.is_comment_processed(comment_id):
            return None
        claimed = current.mark_comment_processed(comment_id)
        self.save(claimed)
        return claimed


    def save(self, pr: PullRequest) -> None:
        self.pull_request = pr

    def reset(self) -> None:
        self.pull_request = PullRequest(
            id=self.pull_request.id,
            title=self.pull_request.title,
            head_sha=self.pull_request.head_sha,
        )


class MockRepoLister(RepoListerPort):
    def __init__(self, repos: list[RepoInfo]) -> None:
        self._repos = repos
        self.list_calls = 0

    def list_repos(self) -> list[RepoInfo]:
        self.list_calls += 1
        return self._repos

class MockPrLister(PrListerPort):
    def __init__(
        self,
        prs: list[OpenPullRequest],
        recent_prs: list[OpenPullRequest] | None = None,
    ) -> None:
        self._prs = prs
        self._recent_prs = recent_prs or []

    def list_open(self, repository: str) -> list[OpenPullRequest]:
        return self._prs

    def list_recent(
        self, repository: str, since: str
    ) -> list[OpenPullRequest]:
        return self._recent_prs

    def get_pr(self, repository: str, pr_number: int) -> OpenPullRequest | None:
        for p in self._prs:
            if p.pr_id.number == pr_number:
                return p
        return None


class RecordingReviewService(ReviewPullRequestPort):
    def __init__(self) -> None:
        self.executed_requests: list[ReviewPullRequestRequest] = []

    def execute(
        self, request: ReviewPullRequestRequest,
    ) -> ReviewPullRequestResponse:
        self.executed_requests.append(request)
        return ReviewPullRequestResponse(reviewed=True, duration_seconds=1.0)

class PerRepoPrLister(PrListerPort):
    def list_open(self, repository: str) -> list[OpenPullRequest]:
        return [
            OpenPullRequest(
                pr_id=PullRequestId(repository=repository, number=1),
                head_sha=CommitSha("abc1234"),
                title="Fix bug",
                is_draft=False,
            )
        ]

    def get_pr(self, repository: str, pr_number: int) -> OpenPullRequest | None:
        return None

class TestPollingDaemon:
    """Tests for PollingDaemon class."""

    @pytest.fixture
    def config(self) -> PollingDaemonConfig:
        return PollingDaemonConfig(
            poll_interval_seconds=1,
            repos_filter=None,
            run_once=True,
        )

    @pytest.fixture
    def mock_review_service(self) -> MagicMock:
        return MagicMock()

    @pytest.fixture
    def daemon(
        self, config: PollingDaemonConfig, mock_review_service: MagicMock
    ) -> PollingDaemon:
        repo_lister = MockRepoLister([RepoInfo("owner/repo1")])
        pr_lister = MockPrLister([])
        return PollingDaemon(
            config=config,
            repo_lister=repo_lister,
            pr_lister=pr_lister,
            review_service=mock_review_service,
        )
    def test_continuous_mode_runs_next_cycle_after_first_sleep(
        self, mock_review_service: MagicMock
    ) -> None:
        config = PollingDaemonConfig(
            poll_interval_seconds=1,
            repos_filter=None,
            run_once=False,
        )
        repo_lister = MockRepoLister([RepoInfo("owner/repo1")])
        daemon = PollingDaemon(
            config=config,
            repo_lister=repo_lister,
            pr_lister=MockPrLister([]),
            review_service=mock_review_service,
        )

        with (
            patch(
                "pr_auto_reviewer.presentation.polling_daemon.polling_daemon.time.sleep",
                side_effect=[None, KeyboardInterrupt],
            ),
            patch(
                "pr_auto_reviewer.presentation.polling_daemon.polling_daemon.logger"
            ) as mock_logger,
        ):
            daemon.start()

        assert repo_lister.list_calls == 2
        mock_logger.info.assert_any_call("PollingDaemon stopped after 2 cycle(s)")

    def test_one_shot_mode_runs_exactly_one_cycle(
        self, mock_review_service: MagicMock
    ) -> None:
        config = PollingDaemonConfig(
            poll_interval_seconds=1,
            repos_filter=None,
            run_once=True,
        )
        repo_lister = MockRepoLister([RepoInfo("owner/repo1")])
        daemon = PollingDaemon(
            config=config,
            repo_lister=repo_lister,
            pr_lister=MockPrLister([]),
            review_service=mock_review_service,
        )

        with (
            patch(
                "pr_auto_reviewer.presentation.polling_daemon.polling_daemon.time.sleep"
            ) as mock_sleep,
            patch(
                "pr_auto_reviewer.presentation.polling_daemon.polling_daemon.logger"
            ) as mock_logger,
        ):
            daemon.start()

        assert repo_lister.list_calls == 1
        mock_sleep.assert_not_called()
        mock_logger.info.assert_any_call("PollingDaemon stopped after 1 cycle(s)")


    def test_does_not_notify_success_when_review_is_skipped(
        self, config: PollingDaemonConfig, mock_review_service: MagicMock
    ) -> None:
        mock_review_service.execute.return_value = ReviewPullRequestResponse(
            reviewed=False,
            duration_seconds=None,
        )
        pull_request = OpenPullRequest(
            pr_id=PullRequestId(repository="owner/repo1", number=7),
            head_sha=CommitSha("abc123"),
            title="Already reviewed fix",
        )
        notifier = FakeNotifier()
        daemon = PollingDaemon(
            config=config,
            repo_lister=MockRepoLister([]),
            pr_lister=MockPrLister([]),
            review_service=mock_review_service,
            notifier=notifier,
        )

        daemon._process_pr(pull_request)

        assert notifier.successes == []

    def test_notifies_success_after_review_completion(
        self, config: PollingDaemonConfig, mock_review_service: MagicMock
    ) -> None:
        mock_review_service.execute.return_value = ReviewPullRequestResponse(
            reviewed=True,
            duration_seconds=134.0,
        )
        pr_id = PullRequestId(repository="owner/repo1", number=7)
        pull_request = OpenPullRequest(
            pr_id=pr_id,
            head_sha=CommitSha("abc123"),
            title="Completed fix",
        )
        notifier = FakeNotifier()
        daemon = PollingDaemon(
            config=config,
            repo_lister=MockRepoLister([]),
            pr_lister=MockPrLister([]),
            review_service=mock_review_service,
            notifier=notifier,
        )

        daemon._process_pr(pull_request)

        assert len(notifier.successes) == 1
        context, detail = notifier.successes[0]
        assert context == "Review complete for owner/repo1 (2m 14s)"
        assert detail == "PR #7"

    def test_processes_recent_closed_pr_commands(
        self, config: PollingDaemonConfig, mock_review_service: MagicMock
    ) -> None:
        """Processes commands for a recently closed pull request."""
        pr_id = PullRequestId(repository="owner/repo1", number=7)
        recent_pr = OpenPullRequest(
            pr_id=pr_id,
            head_sha=CommitSha("abc123"),
            title="Closed fix",
            updated_at="2026-09-11T01:00:00Z",
        )
        stored = PullRequest(
            id=pr_id,
            title=recent_pr.title,
            head_sha=recent_pr.head_sha,
        )
        command_service = RecordingCommandService()
        daemon = PollingDaemon(
            config=config,
            repo_lister=MockRepoLister([RepoInfo("owner/repo1")]),
            pr_lister=MockPrLister([], [recent_pr]),
            review_service=mock_review_service,
            process_commands_service=command_service,
            pr_repository=PullRequestRepositoryFake(stored),
        )

        daemon.start()

        assert [
            (request.repository, request.pull_request_number)
            for request in command_service.commands
        ] == [(pr_id.repository, pr_id.number)]

    def test_does_not_repeat_command_scan_until_pr_activity_changes(
        self, config: PollingDaemonConfig, mock_review_service: MagicMock
    ) -> None:
        """Scans comments once for each pull request activity timestamp."""
        pr_id = PullRequestId(repository="owner/repo1", number=7)
        recent_pr = OpenPullRequest(
            pr_id=pr_id,
            head_sha=CommitSha("abc123"),
            title="Closed fix",
            updated_at="2026-09-11T01:00:00Z",
        )
        repository = PullRequestRepositoryFake(
            PullRequest(id=pr_id, title=recent_pr.title, head_sha=recent_pr.head_sha)
        )
        command_service = RecordingCommandService()
        pr_lister = MockPrLister([], [recent_pr])
        daemon = PollingDaemon(
            config=config,
            repo_lister=MockRepoLister([RepoInfo("owner/repo1")]),
            pr_lister=pr_lister,
            review_service=mock_review_service,
            process_commands_service=command_service,
            pr_repository=repository,
        )

        daemon._run_cycle()
        daemon._run_cycle()
        pr_lister._recent_prs = [
            OpenPullRequest(
                pr_id=pr_id,
                head_sha=recent_pr.head_sha,
                title=recent_pr.title,
                updated_at="2026-09-11T02:00:00Z",
            )
        ]
        daemon._run_cycle()

        assert len(command_service.commands) == 2


    def test_quarantined_command_failure_is_skipped_on_next_cycle(
        self, config: PollingDaemonConfig, mock_review_service: MagicMock,
    ) -> None:
        pr_id = PullRequestId(repository="owner/repo1", number=7)
        recent_pr = OpenPullRequest(
            pr_id=pr_id,
            head_sha=CommitSha("abc123"),
            title="Failed command",
            updated_at="2026-09-11T01:00:00Z",
        )
        repository = PullRequestRepositoryFake(
            PullRequest(id=pr_id, title=recent_pr.title, head_sha=recent_pr.head_sha),
        )
        command_service = MagicMock()
        command_service.execute.side_effect = RuntimeError("tracker unavailable")
        daemon = PollingDaemon(
            config=config,
            repo_lister=MockRepoLister([]),
            pr_lister=MockPrLister([], [recent_pr]),
            review_service=mock_review_service,
            process_commands_service=command_service,
            pr_repository=repository,
            command_failure_backoff=RemoteHostBackoff(
                threshold=1,
                interval_seconds=0,
                quarantine_seconds=60,
            ),
        )

        daemon._process_command_pr(
            recent_pr, command_service, repository,
        )
        daemon._process_command_pr(
            recent_pr, command_service, repository,
        )

        command_service.execute.assert_called_once()

    def test_quarantined_review_failure_is_skipped_on_next_cycle(
        self, config: PollingDaemonConfig, mock_review_service: MagicMock,
    ) -> None:
        pr = OpenPullRequest(
            pr_id=PullRequestId(repository="owner/repo1", number=8),
            head_sha=CommitSha("def456"),
            title="Failed review",
        )
        mock_review_service.execute.side_effect = RepositoryFetchError(
            "repository unavailable",
        )
        daemon = PollingDaemon(
            config=config,
            repo_lister=MockRepoLister([]),
            pr_lister=MockPrLister([]),
            review_service=mock_review_service,
            command_failure_backoff=RemoteHostBackoff(
                threshold=1,
                interval_seconds=0,
                quarantine_seconds=60,
            ),
        )

        daemon._process_pr(pr)
        daemon._process_pr(pr)

        mock_review_service.execute.assert_called_once()
    def test_creation(self, daemon: PollingDaemon) -> None:
        """Creates PollingDaemon with all dependencies."""
        assert daemon is not None

    def test_no_repos(self, config: PollingDaemonConfig, mock_review_service: MagicMock) -> None:
        """Logs warning when no repos found."""
        repo_lister = MockRepoLister([])
        pr_lister = MockPrLister([])
        daemon = PollingDaemon(
            config=config,
            repo_lister=repo_lister,
            pr_lister=pr_lister,
            review_service=mock_review_service,
        )

        with patch("pr_auto_reviewer.presentation.polling_daemon.polling_daemon.logger") as mock_logger:
            daemon.start()
            mock_logger.warning.assert_called_once_with("No repositories found")

    def test_no_prs_does_not_log_repository_details(
        self, config: PollingDaemonConfig, mock_review_service: MagicMock
    ) -> None:
        """Does not log a message for each repository without open PRs."""
        repo_lister = MockRepoLister([RepoInfo("owner/repo1")])
        pr_lister = MockPrLister([])
        daemon = PollingDaemon(
            config=config,
            repo_lister=repo_lister,
            pr_lister=pr_lister,
            review_service=mock_review_service,
        )

        with patch("pr_auto_reviewer.presentation.polling_daemon.polling_daemon.logger") as mock_logger:
            daemon.start()
            mock_logger.debug.assert_not_called()

    def test_skips_draft_prs(
        self, config: PollingDaemonConfig, mock_review_service: MagicMock
    ) -> None:
        """Skips draft PRs."""
        draft_pr = OpenPullRequest(
            pr_id=PullRequestId(repository="owner/repo1", number=1),
            head_sha=CommitSha("abc123"),
            title="WIP",
            is_draft=True,
        )
        repo_lister = MockRepoLister([RepoInfo("owner/repo1")])
        pr_lister = MockPrLister([draft_pr])
        daemon = PollingDaemon(
            config=config,
            repo_lister=repo_lister,
            pr_lister=pr_lister,
            review_service=mock_review_service,
        )

        with patch("pr_auto_reviewer.presentation.polling_daemon.polling_daemon.logger") as mock_logger:
            daemon.start()
            mock_logger.debug.assert_called_with("Skipping draft PR #1")

        mock_review_service.execute.assert_not_called()

    def test_processes_pr_with_shared_execution_control(
        self, mock_review_service: MagicMock
    ) -> None:
        config = PollingDaemonConfig(
            poll_interval_seconds=1,
            repos_filter=None,
            run_once=False,
        )
        open_pr = OpenPullRequest(
            pr_id=PullRequestId(repository="owner/repo1", number=1),
            head_sha=CommitSha("abc123"),
            title="Fix bug",
            is_draft=False,
        )
        coordinator = MagicMock()
        control = ReviewExecutionControl(
            checkpoint_id="checkpoint-1",
            repository="owner/repo1",
            pr_number=1,
            head_sha="abc123",
            review_session="session-1",
            review_start_time=1.0,
            active_elapsed_seconds=2.0,
            segment_start_time=3.0,
            threshold_seconds=600,
            next_resume_cycle=2,
        )
        coordinator.prepare.return_value = ReviewExecutionPreparation(
            control=control,
            should_skip=False,
        )
        mock_review_service.execute.return_value = ReviewPullRequestResponse(
            reviewed=True,
            duration_seconds=1.0,
        )
        daemon = PollingDaemon(
            config=config,
            repo_lister=MockRepoLister([RepoInfo("owner/repo1")]),
            pr_lister=MockPrLister([open_pr]),
            review_service=mock_review_service,
            execution_control_service=coordinator,
        )
        daemon._current_cycle = 1

        daemon._process_pr(open_pr)

        request = mock_review_service.execute.call_args.args[0]
        assert request.execution_control == control
        coordinator.prepare.assert_called_once_with(
            "owner/repo1", 1, "abc123", 1, manual=False
        )
        coordinator.finalize.assert_called_once_with(
            control,
            paused=False,
            failed=False,
            repository="owner/repo1",
            pr_number=1,
            head_sha="abc123",
        )

    def test_execution_control_skip_emits_review_skipped_event(
        self, mock_review_service: MagicMock
    ) -> None:
        config = PollingDaemonConfig(
            poll_interval_seconds=1,
            repos_filter=None,
            run_once=False,
        )
        open_pr = OpenPullRequest(
            pr_id=PullRequestId(repository="owner/repo1", number=1),
            head_sha=CommitSha("abc123"),
            title="Fix bug",
            is_draft=False,
        )
        coordinator = MagicMock()
        coordinator.prepare.return_value = ReviewExecutionPreparation(
            control=None,
            should_skip=True,
        )
        daemon = PollingDaemon(
            config=config,
            repo_lister=MockRepoLister([RepoInfo("owner/repo1")]),
            pr_lister=MockPrLister([open_pr]),
            review_service=mock_review_service,
            execution_control_service=coordinator,
        )
        daemon._current_cycle = 1

        with patch(
            "pr_auto_reviewer.presentation.polling_daemon.polling_daemon.logger"
        ) as mock_logger:
            daemon._process_pr(open_pr)

        mock_logger.info.assert_any_call(
            "LIFECYCLE event=review_skipped repository=%s pr=%d reason=%s",
            "owner/repo1",
            1,
            "execution_control",
        )
        mock_review_service.execute.assert_not_called()

    def test_pause_retains_shared_execution_control(
        self, mock_review_service: MagicMock
    ) -> None:
        config = PollingDaemonConfig(
            poll_interval_seconds=1,
            repos_filter=None,
            run_once=False,
        )
        open_pr = OpenPullRequest(
            pr_id=PullRequestId(repository="owner/repo1", number=1),
            head_sha=CommitSha("abc123"),
            title="Fix bug",
            is_draft=False,
        )
        coordinator = MagicMock()
        control = ReviewExecutionControl(
            checkpoint_id="checkpoint-1",
            repository="owner/repo1",
            pr_number=1,
            head_sha="abc123",
            review_session="session-1",
            review_start_time=1.0,
            active_elapsed_seconds=602.0,
            segment_start_time=3.0,
            threshold_seconds=600,
            next_resume_cycle=2,
        )
        coordinator.prepare.return_value = ReviewExecutionPreparation(
            control=control,
            should_skip=False,
        )
        mock_review_service.execute.return_value = ReviewPullRequestResponse(
            reviewed=False,
            duration_seconds=602.0,
            pause=ReviewPause(
                checkpoint_id="checkpoint-1",
                phase_name="branch",
                completed_turn=4,
                elapsed_seconds=602.0,
                next_resume_cycle=2,
            ),
        )
        daemon = PollingDaemon(
            config=config,
            repo_lister=MockRepoLister([RepoInfo("owner/repo1")]),
            pr_lister=MockPrLister([open_pr]),
            review_service=mock_review_service,
            execution_control_service=coordinator,
        )

        daemon._process_pr(open_pr)

        coordinator.finalize.assert_called_once_with(
            control,
            paused=True,
            failed=False,
            repository="owner/repo1",
            pr_number=1,
            head_sha="abc123",
        )

    def test_processes_open_pr(
        self, config: PollingDaemonConfig, mock_review_service: MagicMock
    ) -> None:
        """Processes open (non-draft) PRs."""
        open_pr = OpenPullRequest(
            pr_id=PullRequestId(repository="owner/repo1", number=1),
            head_sha=CommitSha("abc123"),
            title="Fix bug",
            is_draft=False,
        )
        repo_lister = MockRepoLister([RepoInfo("owner/repo1")])
        pr_lister = MockPrLister([open_pr])
        mock_review_service.execute.return_value = ReviewPullRequestResponse(
            reviewed=True,
            duration_seconds=1.0,
        )

        daemon = PollingDaemon(
            config=config,
            repo_lister=repo_lister,
            pr_lister=pr_lister,
            review_service=mock_review_service,
        )

        with patch("pr_auto_reviewer.presentation.polling_daemon.polling_daemon.logger") as mock_logger:
            daemon.start()
            mock_logger.info.assert_any_call(
                "Reviewed PR #%d in %s", 1, "owner/repo1"
            )

        mock_review_service.execute.assert_called_once()

    def test_force_pr_passes_force_flag(
        self, mock_review_service: MagicMock
    ) -> None:
        """force_pr config sets force=True on the command."""
        config = PollingDaemonConfig(
            poll_interval_seconds=1,
            repos_filter=None,
            run_once=True,
            force_pr=1,
        )
        open_pr = OpenPullRequest(
            pr_id=PullRequestId(repository="owner/repo1", number=1),
            head_sha=CommitSha("abc123"),
            title="Fix bug",
            is_draft=False,
        )
        repo_lister = MockRepoLister([RepoInfo("owner/repo1")])
        pr_lister = MockPrLister([open_pr])
        daemon = PollingDaemon(
            config=config,
            repo_lister=repo_lister,
            pr_lister=pr_lister,
            review_service=mock_review_service,
        )

        with patch(
            "pr_auto_reviewer.presentation.polling_daemon.polling_daemon.logger"
        ) as _mock_logger:
            daemon.start()

        mock_review_service.execute.assert_called_once()
        dispatched = mock_review_service.execute.call_args[0][0]
        assert dispatched.force is True
        assert dispatched.pull_request_number == 1


    def test_force_pr_mismatched_does_not_set_force(
        self, mock_review_service: MagicMock
    ) -> None:
        """force_pr only sets force=True for the matching PR number."""
        config = PollingDaemonConfig(
            poll_interval_seconds=1,
            repos_filter=None,
            run_once=True,
            force_pr=2,
        )
        open_pr = OpenPullRequest(
            pr_id=PullRequestId(repository="owner/repo1", number=1),
            head_sha=CommitSha("abc123"),
            title="Fix bug",
            is_draft=False,
        )
        repo_lister = MockRepoLister([RepoInfo("owner/repo1")])
        pr_lister = MockPrLister([open_pr])
        daemon = PollingDaemon(
            config=config,
            repo_lister=repo_lister,
            pr_lister=pr_lister,
            review_service=mock_review_service,
        )

        with patch(
            "pr_auto_reviewer.presentation.polling_daemon.polling_daemon.logger"
        ) as mock_logger:
            daemon.start()

        mock_review_service.execute.assert_called_once()
        dispatched = mock_review_service.execute.call_args[0][0]
        assert dispatched.force is False
        force_calls = [
            c for c in mock_logger.info.call_args_list
            if "Force-reviewing" in str(c)
        ]
        assert len(force_calls) == 0

    def test_review_request_reaches_service_when_repo_push_timestamp_is_unchanged(
        self, config: PollingDaemonConfig, mock_review_service: MagicMock
    ) -> None:
        pushed_at = "2026-09-11T00:00:00Z"
        tracker = MagicMock()
        tracker.is_stale.return_value = False
        repo_lister = MockRepoLister(
            [RepoInfo("owner/repo1", pushed_at=pushed_at)]
        )
        requested_pr = OpenPullRequest(
            pr_id=PullRequestId(repository="owner/repo1", number=1),
            head_sha=CommitSha("abc123"),
            title="Fix bug",
            review_requested=True,
        )
        daemon = PollingDaemon(
            config=config,
            repo_lister=repo_lister,
            pr_lister=MockPrLister([requested_pr]),
            review_service=mock_review_service,
            update_tracker=tracker,
        )

        daemon.start()

        mock_review_service.execute.assert_called_once()
        dispatched = mock_review_service.execute.call_args.args[0]
        assert dispatched.review_requested is True

    def test_review_request_does_not_repeat_inconclusive_same_sha(
        self, config: PollingDaemonConfig, mock_review_service: MagicMock
    ) -> None:
        tracker = MagicMock()
        tracker.is_stale.return_value = False
        pr_id = PullRequestId(repository="owner/repo1", number=1)
        sha = CommitSha("abc123")
        stored = PullRequest(
            id=pr_id,
            title="Fix bug",
            head_sha=sha,
        ).record_inconclusive_review(sha)
        requested_pr = OpenPullRequest(
            pr_id=pr_id,
            head_sha=sha,
            title="Fix bug",
            review_requested=True,
        )
        daemon = PollingDaemon(
            config=config,
            repo_lister=MockRepoLister([RepoInfo("owner/repo1", pushed_at="same")]),
            pr_lister=MockPrLister([requested_pr]),
            review_service=mock_review_service,
            update_tracker=tracker,
            pr_repository=PullRequestRepositoryFake(stored),
        )

        daemon.start()

        mock_review_service.execute.assert_not_called()

    def test_re_review_request_is_actionable_without_active_reviewer(
        self, config: PollingDaemonConfig, mock_review_service: MagicMock
    ) -> None:
        tracker = MagicMock()
        tracker.is_stale.return_value = False
        pr_id = PullRequestId(repository="owner/repo1", number=1)
        sha = CommitSha("abc123")
        stored = PullRequest(
            id=pr_id,
            title="Fix bug",
            head_sha=sha,
            last_review_request_event_id=1,
        )
        requested_pr = OpenPullRequest(
            pr_id=pr_id,
            head_sha=sha,
            title="Fix bug",
            review_requested=False,
            review_request_event_id=2,
        )
        daemon = PollingDaemon(
            config=config,
            repo_lister=MockRepoLister([RepoInfo("owner/repo1", pushed_at="same")]),
            pr_lister=MockPrLister([requested_pr]),
            review_service=mock_review_service,
            update_tracker=tracker,
            pr_repository=PullRequestRepositoryFake(stored),
        )

        daemon.start()

        mock_review_service.execute.assert_called_once()
        dispatched = mock_review_service.execute.call_args.args[0]
        assert dispatched.review_request_event_id == 2
    def test_dismissed_platform_review_is_not_repeated_after_observation(
        self, config: PollingDaemonConfig, mock_review_service: MagicMock
    ) -> None:
        tracker = MagicMock()
        tracker.is_stale.return_value = False
        pr_id = PullRequestId(repository="owner/repo1", number=1)
        sha = CommitSha("abc123")
        stored = PullRequest(
            id=pr_id,
            title="Fix bug",
            head_sha=sha,
            reviews=(MagicMock(),),
            last_platform_review_id=7,
            last_platform_review_dismissed=True,
        )
        dismissed_pr = OpenPullRequest(
            pr_id=pr_id,
            head_sha=sha,
            title="Fix bug",
            latest_review_id=7,
            latest_review_dismissed=True,
        )
        daemon = PollingDaemon(
            config=config,
            repo_lister=MockRepoLister([RepoInfo("owner/repo1", pushed_at="same")]),
            pr_lister=MockPrLister([dismissed_pr]),
            review_service=mock_review_service,
            update_tracker=tracker,
            pr_repository=PullRequestRepositoryFake(stored),
        )

        daemon.start()

        mock_review_service.execute.assert_not_called()

    def test_dismissed_platform_review_is_actionable_when_repository_is_unchanged(
        self, config: PollingDaemonConfig, mock_review_service: MagicMock
    ) -> None:
        tracker = MagicMock()
        tracker.is_stale.return_value = False
        pr_id = PullRequestId(repository="owner/repo1", number=1)
        sha = CommitSha("abc123")
        stored = PullRequest(
            id=pr_id,
            title="Fix bug",
            head_sha=sha,
            reviews=(MagicMock(),),
            last_platform_review_id=7,
            last_platform_review_dismissed=False,
        )
        dismissed_pr = OpenPullRequest(
            pr_id=pr_id,
            head_sha=sha,
            title="Fix bug",
            latest_review_id=7,
            latest_review_dismissed=True,
        )
        daemon = PollingDaemon(
            config=config,
            repo_lister=MockRepoLister([RepoInfo("owner/repo1", pushed_at="same")]),
            pr_lister=MockPrLister([dismissed_pr]),
            review_service=mock_review_service,
            update_tracker=tracker,
            pr_repository=PullRequestRepositoryFake(stored),
        )

        daemon.start()

        mock_review_service.execute.assert_called_once()
        dispatched = mock_review_service.execute.call_args.args[0]
        assert dispatched.latest_review_id == 7
        assert dispatched.latest_review_dismissed is True


    def test_changed_head_is_actionable_when_repository_is_unchanged(
        self, config: PollingDaemonConfig, mock_review_service: MagicMock
    ) -> None:
        tracker = MagicMock()
        tracker.is_stale.return_value = False
        pr_id = PullRequestId(repository="owner/repo1", number=1)
        old_sha = CommitSha("old123")
        new_sha = CommitSha("new123")
        stored = PullRequest(
            id=pr_id,
            title="Fix bug",
            head_sha=old_sha,
            reviews=(MagicMock(),),
        )
        changed_pr = OpenPullRequest(
            pr_id=pr_id,
            head_sha=new_sha,
            title="Fix bug",
            review_requested=False,
        )
        daemon = PollingDaemon(
            config=config,
            repo_lister=MockRepoLister([RepoInfo("owner/repo1", pushed_at="same")]),
            pr_lister=MockPrLister([changed_pr]),
            review_service=mock_review_service,
            update_tracker=tracker,
            pr_repository=PullRequestRepositoryFake(stored),
        )

        daemon.start()

        mock_review_service.execute.assert_called_once()
        dispatched = mock_review_service.execute.call_args.args[0]
        assert dispatched.head_sha == new_sha.value

    def test_failed_llm_cycle_does_not_mark_repository_seen(
        self, config: PollingDaemonConfig, mock_review_service: MagicMock
    ) -> None:
        from pr_auto_reviewer.domain.exceptions.llm_unavailable_error import (
            LlmUnavailableError,
        )

        tracker = MagicMock()
        tracker.is_stale.return_value = True
        mock_review_service.execute.side_effect = LlmUnavailableError("offline")
        open_pr = OpenPullRequest(
            pr_id=PullRequestId(repository="owner/repo1", number=1),
            head_sha=CommitSha("abc123"),
            title="Fix bug",
        )
        daemon = PollingDaemon(
            config=config,
            repo_lister=MockRepoLister([RepoInfo("owner/repo1", pushed_at="same")]),
            pr_lister=MockPrLister([open_pr]),
            review_service=mock_review_service,
            update_tracker=tracker,
        )

        daemon._run_cycle()

        tracker.mark_seen.assert_not_called()

    def test_llm_failure_cools_down_subsequent_review_cycles(
        self, config: PollingDaemonConfig, mock_review_service: MagicMock
    ) -> None:
        from pr_auto_reviewer.domain.exceptions.llm_unavailable_error import (
            LlmUnavailableError,
        )

        open_pr = OpenPullRequest(
            pr_id=PullRequestId(repository="owner/repo1", number=1),
            head_sha=CommitSha("abc123"),
            title="Fix bug",
        )
        mock_review_service.execute.side_effect = LlmUnavailableError("offline")
        daemon = PollingDaemon(
            config=config,
            repo_lister=MockRepoLister([RepoInfo("owner/repo1")]),
            pr_lister=MockPrLister([open_pr]),
            review_service=mock_review_service,
        )

        daemon._run_cycle()
        daemon._run_cycle()

        mock_review_service.execute.assert_called_once()

    def test_unchanged_repo_skips_open_pr_without_review_request(
        self, config: PollingDaemonConfig, mock_review_service: MagicMock
    ) -> None:
        pushed_at = "2026-09-11T00:00:00Z"
        tracker = MagicMock()
        tracker.is_stale.return_value = False
        repo_lister = MockRepoLister(
            [RepoInfo("owner/repo1", pushed_at=pushed_at)]
        )
        open_pr = OpenPullRequest(
            pr_id=PullRequestId(repository="owner/repo1", number=1),
            head_sha=CommitSha("abc123"),
            title="Fix bug",
        )
        daemon = PollingDaemon(
            config=config,
            repo_lister=repo_lister,
            pr_lister=MockPrLister([open_pr]),
            review_service=mock_review_service,
            update_tracker=tracker,
        )

        daemon.start()

        mock_review_service.execute.assert_not_called()

    def test_handles_empty_diff_error(
        self, config: PollingDaemonConfig, mock_review_service: MagicMock
    ) -> None:
        """Handles EmptyDiffError gracefully."""
        from pr_auto_reviewer.domain.exceptions.empty_diff_error import EmptyDiffError

        open_pr = OpenPullRequest(
            pr_id=PullRequestId(repository="owner/repo1", number=1),
            head_sha=CommitSha("abc123"),
            title="Fix bug",
            is_draft=False,
        )
        repo_lister = MockRepoLister([RepoInfo("owner/repo1")])
        pr_lister = MockPrLister([open_pr])
        mock_review_service.execute.side_effect = EmptyDiffError("empty")

        daemon = PollingDaemon(
            config=config,
            repo_lister=repo_lister,
            pr_lister=pr_lister,
            review_service=mock_review_service,
        )

        with patch("pr_auto_reviewer.presentation.polling_daemon.polling_daemon.logger") as mock_logger:
            daemon.start()
            mock_logger.warning.assert_called_with("Empty diff, skipping PR #%d", 1)
            reviewed_calls = [
                c for c in mock_logger.info.call_args_list
                if "Reviewed PR #1" in str(c)
            ]
            assert len(reviewed_calls) == 0

    def test_handles_repository_fetch_error_gracefully(
        self, config: PollingDaemonConfig, mock_review_service: MagicMock
    ) -> None:
        from pr_auto_reviewer.domain.exceptions.repository_fetch_error import (
            RepositoryFetchError,
        )

        open_pr = OpenPullRequest(
            pr_id=PullRequestId(repository="owner/repo1", number=1),
            head_sha=CommitSha("abc123"),
            title="Fix bug",
            is_draft=False,
        )
        repo_lister = MockRepoLister([RepoInfo("owner/repo1")])
        pr_lister = MockPrLister([open_pr])
        mock_review_service.execute.side_effect = RepositoryFetchError(
            "git@codeberg.org: Permission denied (publickey)."
        )

        daemon = PollingDaemon(
            config=config,
            repo_lister=repo_lister,
            pr_lister=pr_lister,
            review_service=mock_review_service,
        )

        with patch("pr_auto_reviewer.presentation.polling_daemon.polling_daemon.logger") as mock_logger:
            daemon.start()
            fetch_warnings = [
                c for c in mock_logger.warning.call_args_list
                if "Could not fetch repository for PR #%d" in str(c)
                and "Permission denied" in str(c)
            ]
            assert len(fetch_warnings) == 1
            unexpected_calls = [
                c for c in mock_logger.exception.call_args_list
                if "Unexpected error processing PR #1" in str(c)
            ]
            assert len(unexpected_calls) == 0

    def test_repository_fetch_error_continues_to_next_pr(
        self, config: PollingDaemonConfig, mock_review_service: MagicMock
    ) -> None:
        from pr_auto_reviewer.domain.exceptions.repository_fetch_error import (
            RepositoryFetchError,
        )

        first_pr = OpenPullRequest(
            pr_id=PullRequestId(repository="owner/repo1", number=1),
            head_sha=CommitSha("abc123"),
            title="First",
            is_draft=False,
        )
        second_pr = OpenPullRequest(
            pr_id=PullRequestId(repository="owner/repo1", number=2),
            head_sha=CommitSha("def456"),
            title="Second",
            is_draft=False,
        )
        repo_lister = MockRepoLister([RepoInfo("owner/repo1")])
        pr_lister = MockPrLister([first_pr, second_pr])
        mock_review_service.execute.side_effect = [
            RepositoryFetchError("host unreachable"),
            None,
        ]

        daemon = PollingDaemon(
            config=config,
            repo_lister=repo_lister,
            pr_lister=pr_lister,
            review_service=mock_review_service,
        )

        with patch("pr_auto_reviewer.presentation.polling_daemon.polling_daemon.logger"):
            daemon.start()

        assert mock_review_service.execute.call_count == 2
        handled_numbers = [
            c.args[0].pull_request_number for c in mock_review_service.execute.call_args_list
        ]
        assert handled_numbers == [1, 2]

    def test_notifies_inconclusive_review_with_duration(
        self, config: PollingDaemonConfig, mock_review_service: MagicMock
    ) -> None:
        from pr_auto_reviewer.domain.exceptions.review_verdict_error import (
            ReviewVerdictError,
        )

        open_pr = OpenPullRequest(
            pr_id=PullRequestId(repository="owner/repo1", number=1),
            head_sha=CommitSha("abc123"),
            title="Fix bug",
            is_draft=False,
        )
        notifier = FakeNotifier()
        mock_review_service.execute.side_effect = ReviewVerdictError(
            "Review remained inconclusive.", duration_seconds=134.0
        )
        daemon = PollingDaemon(
            config=config,
            repo_lister=MockRepoLister([RepoInfo("owner/repo1")]),
            pr_lister=MockPrLister([open_pr]),
            review_service=mock_review_service,
            notifier=notifier,
        )

        daemon.start()

        assert len(notifier.errors) == 1
        context, error = notifier.errors[0]
        assert context == "Review inconclusive for PR #1 in owner/repo1 (2m 14s)"
        assert str(error) == "Review remained inconclusive."

    def test_handles_review_verdict_error_gracefully(
        self, config: PollingDaemonConfig, mock_review_service: MagicMock
    ) -> None:
        from pr_auto_reviewer.domain.exceptions.review_verdict_error import (
            ReviewVerdictError,
        )

        open_pr = OpenPullRequest(
            pr_id=PullRequestId(repository="owner/repo1", number=1),
            head_sha=CommitSha("abc123"),
            title="Fix bug",
            is_draft=False,
        )
        repo_lister = MockRepoLister([RepoInfo("owner/repo1")])
        pr_lister = MockPrLister([open_pr])
        mock_review_service.execute.side_effect = ReviewVerdictError(
            "Review remained inconclusive after 5 attempts."
        )

        daemon = PollingDaemon(
            config=config,
            repo_lister=repo_lister,
            pr_lister=pr_lister,
            review_service=mock_review_service,
        )

        with patch("pr_auto_reviewer.presentation.polling_daemon.polling_daemon.logger") as mock_logger:
            daemon.start()
            inconclusive_warnings = [
                c for c in mock_logger.warning.call_args_list
                if "Review inconclusive for PR #1 in owner/repo1" in str(c)
            ]
            assert len(inconclusive_warnings) == 1
            assert "duration unavailable" in str(inconclusive_warnings[0])
            assert (
                "same SHA is suppressed until a new review trigger "
                "(new head, review request, platform review change, or "
                "force trigger)"
            ) in str(inconclusive_warnings[0])
            unexpected_calls = [
                c for c in mock_logger.exception.call_args_list
                if "Unexpected error processing PR #1" in str(c)
            ]
            assert len(unexpected_calls) == 0

    def test_signal_handler_raises_keyboard_interrupt(self, daemon):
        daemon._setup_signal_handlers()
        with pytest.raises(KeyboardInterrupt):
            signal.raise_signal(signal.SIGINT)

    def test_daemon_stops_on_keyboard_interrupt(self, daemon):
        with patch(
            "pr_auto_reviewer.presentation.polling_daemon.polling_daemon.logger"
        ) as mock_logger:
            daemon.start()
        mock_logger.info.assert_any_call("PollingDaemon stopped after 1 cycle(s)")

    def test_ctrl_c_stops_daemon_during_blocking_review(
        self, config, mock_review_service,
    ):
        mock_review_service.execute.side_effect = KeyboardInterrupt

        open_pr = OpenPullRequest(
            pr_id=PullRequestId(repository="owner/repo1", number=1),
            head_sha=CommitSha("abc123"),
            title="Fix bug",
            is_draft=False,
        )
        repo_lister = MockRepoLister([RepoInfo("owner/repo1")])
        pr_lister = MockPrLister([open_pr])
        daemon = PollingDaemon(
            config=config,
            repo_lister=repo_lister,
            pr_lister=pr_lister,
            review_service=mock_review_service,
        )

        daemon_thread = threading.Thread(target=daemon.start, daemon=True)
        daemon_thread.start()
        daemon_thread.join(timeout=2)
        assert not daemon_thread.is_alive()

    def test_keyboard_interrupt_preserves_stop_message(self, daemon):
        with patch(
            "pr_auto_reviewer.presentation.polling_daemon.polling_daemon.logger"
        ) as mock_logger:
            daemon.start()
        stopped_calls = [
            c for c in mock_logger.info.call_args_list
            if "PollingDaemon stopped after 1 cycle(s)" in str(c)
        ]
        assert len(stopped_calls) == 1

    def test_allow_list_avoids_repository_discovery(self) -> None:
        config = PollingDaemonConfig(
            poll_interval_seconds=1,
            repos_filter=None,
            run_once=True,
            repos_allow_list=("owner/allowed",),
        )
        repo_lister = MockRepoLister([])
        review_service = RecordingReviewService()
        daemon = PollingDaemon(
            config=config,
            repo_lister=repo_lister,
            pr_lister=PerRepoPrLister(),
            review_service=review_service,
        )

        daemon.start()

        assert repo_lister.list_calls == 0
        assert [
            request.repository
            for request in review_service.executed_requests
        ] == ["owner/allowed"]

    def test_reviews_only_allowed_repositories(self) -> None:
        config = PollingDaemonConfig(
            poll_interval_seconds=1,
            repos_filter=None,
            run_once=True,
            repos_allow_list=("owner/allowed",),
        )
        repo_lister = MockRepoLister(
            [RepoInfo("owner/allowed"), RepoInfo("owner/other")]
        )
        review_service = RecordingReviewService()
        daemon = PollingDaemon(
            config=config,
            repo_lister=repo_lister,
            pr_lister=PerRepoPrLister(),
            review_service=review_service,
        )

        daemon.start()

        reviewed_repositories = [
            request.repository
            for request in review_service.executed_requests
        ]
        assert reviewed_repositories == ["owner/allowed"]

    def test_allow_list_skips_are_debug_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        config = PollingDaemonConfig(
            poll_interval_seconds=1,
            repos_filter=None,
            run_once=True,
            repos_allow_list=("owner/allowed",),
        )
        daemon = PollingDaemon(
            config=config,
            repo_lister=MockRepoLister([]),
            pr_lister=PerRepoPrLister(),
            review_service=RecordingReviewService(),
        )
        repos = [RepoInfo("owner/allowed"), RepoInfo("owner/other")]

        with caplog.at_level(
            logging.INFO,
            logger="pr_auto_reviewer.presentation.polling_daemon.polling_daemon",
        ):
            daemon._allowed_repos(repos)


        assert not any(
            "Skipping repository not in allow list" in record.message
            for record in caplog.records
        )

        caplog.clear()
        with caplog.at_level(
            logging.DEBUG,
            logger="pr_auto_reviewer.presentation.polling_daemon.polling_daemon",
        ):
            daemon._allowed_repos(repos)

        debug_records = [
            record
            for record in caplog.records
            if record.levelno == logging.DEBUG
        ]
        assert len(debug_records) == 1
        assert debug_records[0].message == (
            "Skipping 1 repositories not in allow list"
        )


    def test_cycle_does_not_log_allow_list(self, caplog: pytest.LogCaptureFixture) -> None:
        config = PollingDaemonConfig(
            poll_interval_seconds=1,
            repos_filter=None,
            run_once=True,
            repos_allow_list=("owner/allowed",),
        )
        daemon = PollingDaemon(
            config=config,
            repo_lister=MockRepoLister([RepoInfo("owner/allowed")]),
            pr_lister=PerRepoPrLister(),
            review_service=RecordingReviewService(),
        )

        with caplog.at_level(logging.INFO):
            daemon._run_cycle()

        assert not any(
            "Repository allow list:" in record.message
            for record in caplog.records
        )

    def test_empty_allow_list_reviews_every_repository(self) -> None:
        config = PollingDaemonConfig(
            poll_interval_seconds=1,
            repos_filter=None,
            run_once=True,
            repos_allow_list=(),
        )
        repo_lister = MockRepoLister(
            [RepoInfo("owner/allowed"), RepoInfo("owner/other")]
        )
        review_service = RecordingReviewService()
        daemon = PollingDaemon(
            config=config,
            repo_lister=repo_lister,
            pr_lister=PerRepoPrLister(),
            review_service=review_service,
        )

        daemon.start()

        reviewed_repositories = sorted(
            request.repository
            for request in review_service.executed_requests
        )
        assert reviewed_repositories == ["owner/allowed", "owner/other"]

    def test_reviews_only_matching_platform_when_prefixed(self) -> None:
        config = PollingDaemonConfig(
            poll_interval_seconds=1,
            repos_filter=None,
            run_once=True,
            repos_allow_list=("github:owner/app",),
        )
        repo_lister = MockRepoLister(
            [RepoInfo("github:owner/app"), RepoInfo("forgejo:owner/app")]
        )
        review_service = RecordingReviewService()
        daemon = PollingDaemon(
            config=config,
            repo_lister=repo_lister,
            pr_lister=PerRepoPrLister(),
            review_service=review_service,
        )

        daemon.start()

        reviewed_repositories = [
            request.repository
            for request in review_service.executed_requests
        ]
        assert reviewed_repositories == ["github:owner/app"]
