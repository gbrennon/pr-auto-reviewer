"""PollingDaemon - polls repositories for open PRs and triggers reviews."""

from __future__ import annotations

import logging
import os
import signal
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from pr_auto_reviewer.application.dtos.requests.process_issue_commands_request import (
    ProcessIssueCommandsRequest,
)
from pr_auto_reviewer.application.dtos.requests.review_pull_request_request import (
    ReviewPullRequestRequest,
)
from pr_auto_reviewer.application.ports.inbound.process_issue_commands_port import (
    ProcessIssueCommandsPort,
)
from pr_auto_reviewer.application.ports.inbound.review_pull_request_port import (
    ReviewPullRequestPort,
)
from pr_auto_reviewer.application.ports.outbound.clock_port import ClockPort
from pr_auto_reviewer.application.ports.outbound.daemon_runtime_state_port import (
    DaemonRuntimeStatePort,
)
from pr_auto_reviewer.application.ports.outbound.notifier_port import NotifierPort
from pr_auto_reviewer.application.ports.outbound.pull_request_repository_port import (
    PullRequestRepositoryPort,
)
from pr_auto_reviewer.application.services.pr_identifier_service import (
    PRIdentifierService,
)
from pr_auto_reviewer.domain.entities.pull_request import PullRequest
from pr_auto_reviewer.domain.exceptions.empty_diff_error import EmptyDiffError
from pr_auto_reviewer.domain.exceptions.llm_unavailable_error import LlmUnavailableError
from pr_auto_reviewer.domain.exceptions.remote_operation_quarantined_error import (
    RemoteOperationQuarantinedError,
)
from pr_auto_reviewer.domain.exceptions.repository_fetch_error import (
    RepositoryFetchError,
)
from pr_auto_reviewer.domain.exceptions.review_publish_error import ReviewPublishError
from pr_auto_reviewer.domain.exceptions.review_verdict_error import (
    ReviewVerdictError,
)
from pr_auto_reviewer.domain.services.repository_allow_list import (
    RepositoryAllowList,
)
from pr_auto_reviewer.domain.value_objects.active_review_progress import (
    ActiveReviewProgress,
)
from pr_auto_reviewer.domain.value_objects.daemon_runtime_status import (
    DaemonRuntimeStatus,
)
from pr_auto_reviewer.domain.value_objects.daemon_state import DaemonState
from pr_auto_reviewer.domain.value_objects.review_execution_control import (
    ReviewExecutionControl,
)
from pr_auto_reviewer.infrastructure.client.http_request_counter import (
    HttpRequestCounter,
)
from pr_auto_reviewer.infrastructure.client.remote_host_backoff import (
    RemoteHostBackoff,
)
from pr_auto_reviewer.infrastructure.client.repo_update_tracker import RepoUpdateTracker
from pr_auto_reviewer.infrastructure.temp_file_cleaner import clean_temp_files
from pr_auto_reviewer.presentation.polling_daemon.polling_daemon_config import (
    PollingDaemonConfig,
)
from pr_auto_reviewer.presentation.ports import (
    OpenPullRequest,
    PrListerPort,
    RepoInfo,
    RepoListerPort,
)
from pr_auto_reviewer.presentation.ports.config_reloader_port import (
    ConfigReloaderPort,
)

logger = logging.getLogger(__name__)
COMMAND_LOOKBACK_DAYS = 7
_LLM_FAILURE_COOLDOWN_SECONDS = 300
_MAX_EXCEPTION_CAUSE_DEPTH = 3
_MAX_EXCEPTION_MESSAGE_LENGTH = 240


class PollingDaemon:
    def __init__(
        self,
        config: PollingDaemonConfig,
        repo_lister: RepoListerPort,
        pr_lister: PrListerPort,
        review_service: ReviewPullRequestPort,
        *,
        notifier: NotifierPort | None = None,
        update_tracker: RepoUpdateTracker | None = None,
        repository_allow_list: RepositoryAllowList | None = None,
        process_commands_service: ProcessIssueCommandsPort | None = None,
        pr_repository: PullRequestRepositoryPort | None = None,
        runtime_state: DaemonRuntimeStatePort | None = None,
        config_reloader: ConfigReloaderPort | None = None,
        command_failure_backoff: RemoteHostBackoff | None = None,
        clock: ClockPort | None = None,
        sleeper: Callable[[float], None] | None = None,
        monotonic: Callable[[], float] | None = None,
    ) -> None:
        self._config = config
        self._repo_lister = repo_lister
        self._pr_lister = pr_lister
        self._review_service = review_service
        self._notifier = notifier
        self._update_tracker = update_tracker
        self._repository_allow_list = (
            repository_allow_list
            if repository_allow_list is not None
            else RepositoryAllowList.from_entries(config.repos_allow_list)
        )
        self._process_commands_service = process_commands_service
        self._pr_repository = pr_repository
        self._runtime_state = runtime_state
        self._config_reloader = config_reloader
        self._clock = clock
        self._sleeper = sleeper
        self._monotonic = monotonic
        self._command_failure_backoff = (
            command_failure_backoff
            if command_failure_backoff is not None
            else RemoteHostBackoff()
        )
        self._force_pr = getattr(config, "force_pr", None)
        self._llm_retry_at = 0.0
        self._current_cycle = 0
        self._cycle_error: str | None = None
        self._cycle_consumed = False
        self._cycle_overrun = False
        self._review_elapsed_seconds: float | None = None
        self._pause_reason: str | None = None
        self._checkpoint_phase_name: str | None = None
        self._checkpoint_phase_index: int | None = None
        self._checkpoint_turn: int | None = None
        self._checkpoint_next_resume_cycle: int | None = None
        self._paused_review: ActiveReviewProgress | None = None
        self._prioritized_checkpoint_ids: set[tuple[str, int, str]] = set()
        self._cycle_started_at: float | None = None
        self._setup_signal_handlers()

    def start(self) -> None:
        """Start the polling loop."""
        logger.info(
            f"Starting PollingDaemon (interval={self._config.poll_interval_seconds}s, "
            f"run_once={self._config.run_once})"
        )
        try:
            deleted = clean_temp_files()
            if deleted:
                logger.info("Cleaned up %d stale temp file(s)", deleted)
        except Exception:
            logger.warning("Temp file cleanup failed, continuing", exc_info=True)

        cycle = 0
        self._record_runtime_status(DaemonState.IDLE, cycle=0)
        try:
            while True:
                cycle += 1
                self._current_cycle = cycle
                cycle_started_at = self._monotonic_now()
                self._cycle_started_at = cycle_started_at
                self._run_cycle()
                cycle_elapsed = self._monotonic_now() - cycle_started_at
                if cycle_elapsed > self._config.poll_interval_seconds:
                    self._cycle_overrun = True

                if self._config.run_once:
                    break

                interval = self._config.poll_interval_seconds
                delay = self._next_cycle_delay(
                    cycle_started_at,
                    interval,
                    now=self._monotonic_now(),
                )
                next_at = (self._now() + timedelta(seconds=delay)).isoformat()
                cycle_error = self._cycle_error
                self._record_runtime_status(
                    DaemonState.ERROR if cycle_error is not None else DaemonState.IDLE,
                    next_cycle_at=next_at,
                    cycle=cycle,
                    error=cycle_error,
                )
                self._sleep(delay)
        except KeyboardInterrupt:
            pass
        finally:
            self._record_runtime_status(DaemonState.STOPPED, cycle=cycle)

        logger.info(f"PollingDaemon stopped after {cycle} cycle(s)")

    @staticmethod
    def _next_cycle_delay(
        started_at: float,
        interval: int,
        *,
        now: float | None = None,
    ) -> float:
        current = time.monotonic() if now is None else now
        elapsed = max(0.0, current - started_at)
        boundary_count = int(elapsed // interval) + 1
        return max(0.0, boundary_count * interval - elapsed)

    def _now(self) -> datetime:
        return self._clock.now() if self._clock is not None else datetime.now(UTC)

    def _monotonic_now(self) -> float:
        return self._monotonic() if self._monotonic is not None else time.monotonic()

    def _sleep(self, delay: float) -> None:
        (self._sleeper or time.sleep)(delay)

    def _check_config_reload(self) -> None:
        if self._config_reloader is None:
            return
        new_config = self._config_reloader.check_for_reload()
        new_daemon_config = replace(
            self._config,
            poll_interval_seconds=new_config.poll_interval,
            repos_allow_list=new_config.repos_allow_list,
            repos_filter=new_config.repos_filter or None,
        )
        holder = self.__dict__
        holder["_config"] = new_daemon_config
        holder["_repository_allow_list"] = RepositoryAllowList.from_entries(
            new_config.repos_allow_list
        )
        self._record_runtime_status(DaemonState.IDLE)

    def _record_runtime_status(
        self,
        state: DaemonState,
        *,
        current_review: ActiveReviewProgress | None = None,
        next_cycle_at: str | None = None,
        cycle: int = 0,
        error: str | None = None,
    ) -> None:
        if self._runtime_state is None:
            return
        if current_review is None:
            current_review = self._paused_review
        now_str = self._now().isoformat()
        checkpoints = self._runtime_state.list_checkpoints()
        policy = self._config.review_time_policy
        status = DaemonRuntimeStatus(
            pid=os.getpid(),
            daemon_mode=not self._config.run_once,
            state=state,
            updated_at=now_str,
            poll_interval_seconds=self._config.poll_interval_seconds,
            allowed_repositories=self._config.repos_allow_list,
            current_cycle=cycle or self._current_cycle,
            next_cycle_at=next_cycle_at,
            current_review=current_review,
            last_error=error,
            last_error_at=now_str if error else None,
            review_elapsed_seconds=self._review_elapsed_seconds,
            review_threshold_seconds=policy.threshold_seconds,
            cycle_overrun=self._cycle_overrun,
            pause_reason=self._pause_reason,
            checkpoint_phase_name=self._checkpoint_phase_name,
            checkpoint_phase_index=self._checkpoint_phase_index,
            checkpoint_turn=self._checkpoint_turn,
            resumable_checkpoint_count=len(checkpoints),
            next_resume_cycle=(
                self._checkpoint_next_resume_cycle
                if self._checkpoint_next_resume_cycle is not None
                else min(
                    (checkpoint.next_resume_cycle for checkpoint in checkpoints),
                    default=None,
                )
            ),
        )
        self._runtime_state.record_status(status)

    def _setup_signal_handlers(self) -> None:
        def handle_signal(signum: int, frame: object) -> None:
            logger.info("Shutdown signal received, stopping...")
            raise KeyboardInterrupt

        signal.signal(signal.SIGINT, handle_signal)
        signal.signal(signal.SIGTERM, handle_signal)

    def _execution_control_for(
        self, pr: OpenPullRequest
    ) -> tuple[ReviewExecutionControl | None, bool]:
        if self._config.run_once or self._runtime_state is None:
            return None, False
        checkpoint = self._runtime_state.read_checkpoint(
            pr.pr_id.repository,
            pr.pr_id.number,
        )
        if checkpoint is not None and checkpoint.head_sha == str(pr.head_sha):
            if checkpoint.next_resume_cycle > self._current_cycle:
                self._log_checkpoint_event(
                    "checkpoint_rejection",
                    pr,
                    reason="not_due",
                )
                return None, True
            checkpoint = self._runtime_state.claim_checkpoint(
                pr.pr_id.repository,
                pr.pr_id.number,
                str(pr.head_sha),
                os.getpid(),
                self._current_cycle,
            )
            if checkpoint is None:
                self._log_checkpoint_event(
                    "checkpoint_rejection",
                    pr,
                    reason="already_claimed_or_not_due",
                )
                return None, True
            self._log_checkpoint_event("checkpoint_claim", pr, reason="claimed")
            self._log_checkpoint_event("checkpoint_resume", pr, reason="claimed")
        elif checkpoint is not None:
            stale_sha = checkpoint.head_sha
            self._runtime_state.claim_checkpoint(
                pr.pr_id.repository,
                pr.pr_id.number,
                str(pr.head_sha),
                os.getpid(),
                self._current_cycle,
            )
            self._runtime_state.clear_checkpoint(
                pr.pr_id.repository,
                pr.pr_id.number,
                stale_sha,
            )
            self._clear_pause_telemetry(clear_overrun=True)
            self._log_checkpoint_event(
                "checkpoint_stale_discard",
                pr,
                reason="head_mismatch",
            )
            checkpoint = None
        segment_start_time = self._now().isoformat()
        review_start_time = (
            checkpoint.review_start_time
            if checkpoint is not None
            else segment_start_time
        )
        prior_active_elapsed_seconds = (
            checkpoint.active_elapsed_seconds if checkpoint is not None else 0.0
        )
        policy = self._config.review_time_policy
        return (
            ReviewExecutionControl(
                repository=pr.pr_id.repository,
                pr_number=pr.pr_id.number,
                head_sha=str(pr.head_sha),
                review_start_time=review_start_time,
                poll_interval_seconds=policy.poll_interval_seconds,
                threshold_seconds=policy.threshold_seconds,
                current_cycle=self._current_cycle,
                checkpoint=checkpoint,
                segment_start_time=segment_start_time,
                prior_active_elapsed_seconds=prior_active_elapsed_seconds,
            ),
            False,
        )

    def _reset_resume_telemetry(self) -> None:
        self._pause_reason = None
        self._checkpoint_phase_name = None
        self._checkpoint_phase_index = None
        self._checkpoint_turn = None
        self._checkpoint_next_resume_cycle = None
        self._paused_review = None

    def _clear_pause_telemetry(self, *, clear_overrun: bool = False) -> None:
        self._review_elapsed_seconds = None
        self._pause_reason = None
        self._checkpoint_phase_name = None
        self._checkpoint_phase_index = None
        self._checkpoint_turn = None
        self._checkpoint_next_resume_cycle = None
        self._paused_review = None
        if clear_overrun:
            self._cycle_overrun = False

    def _release_claim(self, control: ReviewExecutionControl | None) -> None:
        checkpoint = control.checkpoint if control is not None else None
        if self._runtime_state is None or checkpoint is None:
            return
        self._runtime_state.release_checkpoint(
            checkpoint.repository,
            checkpoint.pr_number,
            checkpoint.head_sha,
            os.getpid(),
        )

    def _log_checkpoint_event(
        self,
        event: str,
        pr: OpenPullRequest,
        *,
        reason: str,
        elapsed: float | None = None,
        threshold: int | None = None,
        phase: str | None = None,
        turn: int | None = None,
        cycle: int | None = None,
    ) -> None:
        logger.info(
            "%s repository=%s pr=%d head_sha=%s cycle=%s elapsed=%s threshold=%s "
            "phase=%s turn=%s reason=%s",
            event,
            pr.pr_id.repository,
            pr.pr_id.number,
            str(pr.head_sha)[:7],
            self._current_cycle if cycle is None else cycle,
            elapsed,
            self._config.review_time_policy.threshold_seconds
            if threshold is None
            else threshold,
            phase,
            turn,
            reason,
        )

    def _process_pr(self, pr: OpenPullRequest) -> None:
        """Process a single PR - dispatch review command."""
        if self._monotonic_now() < self._llm_retry_at:
            logger.info(
                "Skipping PR #%d in %s while LLM failure cooldown is active",
                pr.pr_id.number,
                pr.pr_id.repository,
            )
            self._record_runtime_status(DaemonState.IDLE)
            return
        force = self._force_pr == pr.pr_id.number
        failure_key = f"review:{pr.pr_id.repository}#{pr.pr_id.number}"
        try:
            self._command_failure_backoff.before_operation(failure_key)
        except RemoteOperationQuarantinedError:
            logger.warning(
                "Skipping quarantined review for PR #%d in %s",
                pr.pr_id.number,
                pr.pr_id.repository,
            )
            self._record_runtime_status(DaemonState.IDLE)
            return
        logger.info(
            "Reviewing PR #%d in %s (title=%r, sha=%s)",
            pr.pr_id.number,
            pr.pr_id.repository,
            pr.title,
            str(pr.head_sha)[:7],
        )
        execution_control, should_skip = self._execution_control_for(pr)
        if should_skip:
            logger.info(
                "Skipping PR #%d in %s until its resumable checkpoint is due",
                pr.pr_id.number,
                pr.pr_id.repository,
            )
            self._record_runtime_status(DaemonState.IDLE)
            return

        self._reset_resume_telemetry()
        active = ActiveReviewProgress(
            repository=pr.pr_id.repository,
            pr_number=pr.pr_id.number,
            pr_title=pr.title,
            head_sha=str(pr.head_sha),
            started_at=self._now().isoformat(),
        )
        self._record_runtime_status(DaemonState.REVIEWING, current_review=active)
        self._log_checkpoint_event("review_start", pr, reason="dispatch")

        request = ReviewPullRequestRequest(
            repository=pr.pr_id.repository,
            pull_request_number=pr.pr_id.number,
            head_sha=str(pr.head_sha),
            title=pr.title,
            description=pr.description,
            force=force,
            review_requested=pr.review_requested,
            review_request_event_id=pr.review_request_event_id,
            latest_review_id=pr.latest_review_id,
            latest_review_dismissed=pr.latest_review_dismissed,
            target_branch=pr.target_branch,
            execution_control=execution_control,
        )

        HttpRequestCounter.instance().reset()
        failure_error: str | None = None
        terminal_completed = False
        paused = False
        try:
            result = self._review_service.execute(request)
            if self._cycle_started_at is not None:
                cycle_elapsed = self._monotonic_now() - self._cycle_started_at
                if cycle_elapsed > self._config.poll_interval_seconds:
                    self._cycle_consumed = True
                    self._cycle_overrun = True
                    self._log_checkpoint_event(
                        "review_cycle_overrun",
                        pr,
                        reason="poll_interval_exceeded",
                        elapsed=cycle_elapsed,
                    )
            if not result.reviewed and result.pause is not None:
                paused = True
                self._paused_review = active
                self._cycle_consumed = True
                self._cycle_overrun = True
                self._review_elapsed_seconds = result.pause.elapsed_seconds
                self._pause_reason = result.pause.pause_reason
                self._checkpoint_phase_name = result.pause.phase_name
                self._checkpoint_phase_index = result.pause.phase_index
                self._checkpoint_turn = result.pause.completed_turn
                self._checkpoint_next_resume_cycle = result.pause.next_resume_cycle
                self._log_checkpoint_event(
                    "review_pause",
                    pr,
                    reason=result.pause.pause_reason,
                    elapsed=result.pause.elapsed_seconds,
                    threshold=result.pause.threshold_seconds,
                    phase=result.pause.phase_name,
                    turn=result.pause.completed_turn,
                    cycle=result.pause.next_resume_cycle,
                )
                logger.info(
                    "Paused review for PR #%d in %s at cycle %d",
                    pr.pr_id.number,
                    pr.pr_id.repository,
                    result.pause.next_resume_cycle,
                )
                return
            if not result.reviewed:
                terminal_completed = True
                self._log_checkpoint_event(
                    "review_complete",
                    pr,
                    reason="already_reviewed_or_skipped",
                )
                return
            if (
                result.duration_seconds is not None
                and result.duration_seconds > self._config.poll_interval_seconds
            ):
                self._cycle_consumed = True
                self._cycle_overrun = True
                self._review_elapsed_seconds = result.duration_seconds
                self._log_checkpoint_event(
                    "review_cycle_overrun",
                    pr,
                    reason="review_duration_exceeded",
                    elapsed=result.duration_seconds,
                )
            terminal_completed = True
            self._log_checkpoint_event(
                "review_complete",
                pr,
                reason="reviewed",
                elapsed=result.duration_seconds,
            )
            logger.info("Reviewed PR #%d in %s", pr.pr_id.number, pr.pr_id.repository)
            if self._notifier:
                if result.duration_seconds is None:
                    raise RuntimeError("Completed review did not report a duration")
                duration = self._format_duration(result.duration_seconds)
                self._notifier.notify_success(
                    (
                        "Review complete for "
                        f"{PRIdentifierService.normalize_repository(pr.pr_id.repository)} "
                        f"({duration})"
                    ),
                    f"PR #{pr.pr_id.number}",
                )
        except EmptyDiffError:
            terminal_completed = True
            logger.warning("Empty diff, skipping PR #%d", pr.pr_id.number)
        except RepositoryFetchError as e:
            failure_error = self._exception_message(e)
            self._cycle_error = failure_error
            logger.warning(
                "Could not fetch repository for PR #%d in %s: %s; will retry next cycle",
                pr.pr_id.number,
                pr.pr_id.repository,
                e,
            )
        except LlmUnavailableError as e:
            failure_error = self._exception_message(e)
            self._cycle_error = failure_error
            self._llm_retry_at = self._monotonic_now() + _LLM_FAILURE_COOLDOWN_SECONDS
            logger.error("LLM unavailable, will retry after cooldown")
            if self._notifier:
                self._notifier.notify_error(
                    f"LLM unavailable for PR #{pr.pr_id.number} in {pr.pr_id.repository}",
                    e,
                )
            raise
        except ReviewPublishError as e:
            failure_error = self._exception_message(e)
            self._cycle_error = failure_error
            logger.error("Publish failed for PR #%d: %s", pr.pr_id.number, e)
        except ReviewVerdictError as e:
            failure_error = self._review_failure_message(pr, e)
            self._cycle_error = failure_error
            duration = (
                self._format_duration(e.duration_seconds)
                if e.duration_seconds is not None
                else "duration unavailable"
            )
            message = (
                f"Review inconclusive for PR #{pr.pr_id.number} in "
                f"{pr.pr_id.repository} ({duration})"
            )
            logger.warning(
                "%s; same SHA is suppressed until a new review trigger "
                "(new head, review request, platform review change, or force trigger)",
                message,
            )
            if self._notifier:
                self._notifier.notify_error(message, e)
        except Exception as e:
            failure_error = self._exception_message(e)
            self._cycle_error = failure_error
            logger.exception("Unexpected error processing PR #%d", pr.pr_id.number)
        finally:
            if (
                self._runtime_state is not None
                and execution_control is not None
                and execution_control.checkpoint is not None
            ):
                try:
                    if paused:
                        pass
                    elif failure_error is not None:
                        self._release_claim(execution_control)
                        self._log_checkpoint_event(
                            "checkpoint_release",
                            pr,
                            reason="review_failure",
                        )
                    elif terminal_completed:
                        self._runtime_state.clear_checkpoint(
                            pr.pr_id.repository,
                            pr.pr_id.number,
                            str(pr.head_sha),
                        )
                except Exception:
                    logger.exception(
                        "checkpoint_cleanup_failed repository=%s pr=%d head_sha=%s "
                        "cycle=%d reason=cleanup_error",
                        pr.pr_id.repository,
                        pr.pr_id.number,
                        str(pr.head_sha)[:7],
                        self._current_cycle,
                    )
            if terminal_completed:
                self._clear_pause_telemetry()
            self._record_runtime_status(
                (
                    DaemonState.REVIEWING
                    if paused
                    else (
                        DaemonState.ERROR
                        if failure_error is not None
                        else DaemonState.IDLE
                    )
                ),
                current_review=active if paused else None,
                error=failure_error,
            )
            HttpRequestCounter.instance().log_summary()
            if failure_error is None:
                self._command_failure_backoff.record_success(failure_key)
            else:
                self._command_failure_backoff.record_failure(failure_key)

    @staticmethod
    def _format_duration(duration_seconds: float) -> str:
        total_seconds = max(0, int(duration_seconds))
        minutes, seconds = divmod(total_seconds, 60)
        return f"{minutes}m {seconds:02d}s"

    @staticmethod
    def _exception_message(error: BaseException) -> str:
        parts: list[str] = []
        seen: set[int] = set()
        current: BaseException | None = error
        for _ in range(_MAX_EXCEPTION_CAUSE_DEPTH):
            if current is None or id(current) in seen:
                break
            seen.add(id(current))
            detail = type(current).__name__
            message = str(current).strip()
            if message:
                detail = f"{detail}: {message[:_MAX_EXCEPTION_MESSAGE_LENGTH]}"
            parts.append(detail)
            current = current.__cause__ or current.__context__
        return "; caused by ".join(parts)

    def _review_failure_message(
        self, pr: OpenPullRequest, error: ReviewVerdictError
    ) -> str:
        """Add repository, PR, and head context to a verdict failure."""
        return (
            f"Review for {self._qualified_pr_identity(pr)} at head "
            f"{pr.head_sha} failed: {self._exception_message(error)}"
        )

    def _qualified_pr_identity(self, pr: OpenPullRequest) -> str:
        repository = pr.pr_id.repository
        if ":" not in repository:
            platform = (
                self._config.platforms[0]
                if len(self._config.platforms) == 1
                else "forgejo"
            )
            repository = f"{platform}:{repository}"
        return f"{repository}#{pr.pr_id.number}"

    def _allowed_repos(self, repos: list[RepoInfo]) -> list[RepoInfo]:
        """Drop repositories the configured allow list does not permit."""
        if self._repository_allow_list.allows_every_repository:
            return repos

        allowed = [
            repo for repo in repos if self._repository_allow_list.allows(repo.full_name)
        ]
        self._log_repo_filtering(repos, allowed)
        return allowed

    def _log_repo_filtering(
        self, repos: list[RepoInfo], allowed: list[RepoInfo]
    ) -> None:
        """Report the number of repositories dropped by the allow list."""
        skipped_count = len(repos) - len(allowed)
        if skipped_count:
            logger.debug("Skipping %d repositories not in allow list", skipped_count)
        if not allowed:
            logger.warning("No repositories remain after allow-list filtering")

    def _run_cycle(self) -> None:
        """Refresh settings and execute one polling cycle."""
        self._cycle_error = None
        self._cycle_consumed = False
        self._prioritized_checkpoint_ids = set()
        if self._pause_reason is None:
            self._cycle_overrun = False
        self._check_config_reload()
        repos = self._allowed_repos(self._repositories_to_poll())

        try:
            self._process_due_checkpoints()
            if self._cycle_consumed:
                return
            if not repos:
                logger.warning("No repositories found")
                return
            for info in repos:
                self._process_repo(info)
                if self._cycle_consumed:
                    break
        except LlmUnavailableError:
            logger.warning("LLM unavailable — cancelling this cycle")

    def _repositories_to_poll(self) -> list[RepoInfo]:
        """Build repository candidates without discovery when an allow list exists."""
        if not self._repository_allow_list.allows_every_repository:
            return [
                RepoInfo(name)
                for name in self._repository_allow_list.candidates(
                    self._config.platforms
                )
            ]
        return self._repo_lister.list_repos()

    def _process_due_checkpoints(self) -> None:
        if self._config.run_once or self._runtime_state is None:
            return
        due = sorted(
            (
                checkpoint
                for checkpoint in self._runtime_state.list_checkpoints()
                if checkpoint.next_resume_cycle <= self._current_cycle
            ),
            key=lambda checkpoint: (
                checkpoint.next_resume_cycle,
                checkpoint.repository,
                checkpoint.pr_number,
            ),
        )
        for checkpoint in due:
            if not self._repository_allow_list.allows(checkpoint.repository):
                self._log_checkpoint_event_for_identity(
                    "checkpoint_rejection",
                    checkpoint,
                    reason="repository_not_allowed",
                )
                continue
            open_prs = self._pr_lister.list_open(checkpoint.repository)
            candidate = next(
                (pr for pr in open_prs if pr.pr_id.number == checkpoint.pr_number),
                None,
            )
            if candidate is None:
                continue
            identity = (
                candidate.pr_id.repository,
                candidate.pr_id.number,
                str(candidate.head_sha),
            )
            if str(candidate.head_sha) != checkpoint.head_sha:
                self._discard_stale_checkpoint(checkpoint, candidate)
                continue
            self._prioritized_checkpoint_ids.add(identity)
            if candidate.is_draft:
                continue
            self._log_checkpoint_event(
                "checkpoint_resume",
                candidate,
                reason="due",
                cycle=self._current_cycle,
            )
            self._process_pr(candidate)
            if self._cycle_consumed:
                return

    def _log_checkpoint_event_for_identity(
        self,
        event: str,
        checkpoint: object,
        *,
        reason: str,
    ) -> None:
        repository = getattr(checkpoint, "repository", "")
        pr_number = getattr(checkpoint, "pr_number", 0)
        head_sha = getattr(checkpoint, "head_sha", "")
        logger.info(
            "%s repository=%s pr=%d head_sha=%s cycle=%d elapsed=%s threshold=%d "
            "phase=%s turn=%s reason=%s",
            event,
            repository,
            pr_number,
            str(head_sha)[:7],
            self._current_cycle,
            self._review_elapsed_seconds,
            self._config.review_time_policy.threshold_seconds,
            self._checkpoint_phase_name,
            self._checkpoint_turn,
            reason,
        )

    def _discard_stale_checkpoint(
        self,
        checkpoint: object,
        current_pr: OpenPullRequest,
    ) -> None:
        if self._runtime_state is None:
            return
        repository = getattr(checkpoint, "repository", "")
        pr_number = getattr(checkpoint, "pr_number", 0)
        head_sha = getattr(checkpoint, "head_sha", "")
        self._runtime_state.claim_checkpoint(
            repository,
            pr_number,
            str(current_pr.head_sha),
            os.getpid(),
            self._current_cycle,
        )
        self._runtime_state.clear_checkpoint(repository, pr_number, str(head_sha))
        self._clear_pause_telemetry(clear_overrun=True)
        self._log_checkpoint_event(
            "checkpoint_stale_discard",
            current_pr,
            reason="head_mismatch",
        )

    def _process_repo(self, info: RepoInfo) -> None:
        """Process review and comment commands for one repository."""
        recent_prs = self._pr_lister.list_recent(
            info.full_name,
            (self._now() - timedelta(days=COMMAND_LOOKBACK_DAYS)).isoformat(),
        )
        self._process_command_prs(recent_prs)
        open_prs = self._pr_lister.list_open(info.full_name)
        self._process_command_prs(open_prs)
        open_prs = self._include_configured_force_pr(info.full_name, open_prs)
        repo_is_stale = self._repo_is_stale(info)
        actionable_prs = self._actionable_prs(open_prs, repo_is_stale)
        resumable_prs = self._resumable_prs(open_prs)
        resumable_ids = {self._qualified_pr_identity(pr) for pr in resumable_prs}
        actionable_prs = [
            *resumable_prs,
            *[
                pr
                for pr in actionable_prs
                if self._qualified_pr_identity(pr) not in resumable_ids
                and (
                    pr.pr_id.repository,
                    pr.pr_id.number,
                    str(pr.head_sha),
                )
                not in self._prioritized_checkpoint_ids
            ],
        ]

        if not open_prs or not actionable_prs:
            self._mark_repo_seen(info)
            return

        for pr in actionable_prs:
            if pr.is_draft:
                logger.debug(f"Skipping draft PR #{pr.pr_id.number}")
                continue
            self._process_pr(pr)
            if self._cycle_consumed:
                break

        self._mark_repo_seen(info)

    def _process_command_prs(self, prs: list[OpenPullRequest]) -> None:
        service = self._process_commands_service
        repository = self._pr_repository
        if service is None or repository is None:
            return
        unique_prs = {pr.pr_id: pr for pr in prs}.values()
        for pr in unique_prs:
            self._process_command_pr(pr, service, repository)

    def _process_command_pr(
        self,
        pr: OpenPullRequest,
        service: ProcessIssueCommandsPort,
        repository: PullRequestRepositoryPort,
    ) -> None:
        stored = repository.find(pr.pr_id)
        if stored is None or not pr.updated_at:
            return
        if stored.last_command_checked_at == pr.updated_at:
            return
        failure_key = f"command:{pr.pr_id.repository}#{pr.pr_id.number}"
        try:
            self._command_failure_backoff.before_operation(failure_key)
        except RemoteOperationQuarantinedError:
            logger.warning(
                "Skipping quarantined command processing for PR #%d in %s",
                pr.pr_id.number,
                pr.pr_id.repository,
            )
            return
        try:
            service.execute(
                ProcessIssueCommandsRequest(
                    repository=pr.pr_id.repository,
                    pull_request_number=pr.pr_id.number,
                )
            )
        except Exception:
            self._command_failure_backoff.record_failure(failure_key)
            logger.exception(
                "Failed to process commands for PR #%d in %s",
                pr.pr_id.number,
                pr.pr_id.repository,
            )
            return
        self._command_failure_backoff.record_success(failure_key)
        refreshed = repository.find(pr.pr_id) or stored
        repository.save(refreshed.record_command_check(pr.updated_at))

    def _include_configured_force_pr(
        self, repository: str, open_prs: list[OpenPullRequest]
    ) -> list[OpenPullRequest]:
        if self._force_pr is None:
            return open_prs
        if any(pr.pr_id.number == self._force_pr for pr in open_prs):
            return open_prs
        forced = self._pr_lister.get_pr(repository, self._force_pr)
        if forced is None:
            return open_prs
        logger.info(
            "Force-fetched PR #%d in %s (state-agnostic)",
            self._force_pr,
            repository,
        )
        return [*open_prs, forced]

    def _repo_is_stale(self, info: RepoInfo) -> bool:
        if self._update_tracker is None:
            return True
        return self._update_tracker.is_stale(info.full_name, info.pushed_at)

    def _mark_repo_seen(self, info: RepoInfo) -> None:
        if self._update_tracker is None or info.pushed_at is None:
            return
        self._update_tracker.mark_seen(info.full_name, info.pushed_at)

    def _actionable_prs(
        self, open_prs: list[OpenPullRequest], repo_is_stale: bool
    ) -> list[OpenPullRequest]:
        if repo_is_stale:
            return open_prs
        return [pr for pr in open_prs if self._is_actionable_pr(pr)]

    def _resumable_prs(self, open_prs: list[OpenPullRequest]) -> list[OpenPullRequest]:
        if self._runtime_state is None:
            return []
        checkpoints = {
            (checkpoint.repository, checkpoint.pr_number, checkpoint.head_sha)
            for checkpoint in self._runtime_state.list_checkpoints()
            if checkpoint.next_resume_cycle <= self._current_cycle
        }
        return [
            pr
            for pr in open_prs
            if (
                (pr.pr_id.repository, pr.pr_id.number, str(pr.head_sha)) in checkpoints
                and (
                    pr.pr_id.repository,
                    pr.pr_id.number,
                    str(pr.head_sha),
                )
                not in self._prioritized_checkpoint_ids
            )
        ]

    def _is_actionable_pr(self, pr: OpenPullRequest) -> bool:
        if pr.pr_id.number == self._force_pr:
            return True
        if self._pr_repository is None:
            actionable = pr.review_requested
        else:
            stored = self._pr_repository.find(pr.pr_id)
            if stored is None:
                return True
            actionable = (
                stored.needs_review(pr.head_sha)
                or (
                    pr.review_request_event_id is not None
                    and pr.review_request_event_id
                    > (stored.last_review_request_event_id or 0)
                )
                or self._platform_review_actionable(pr, stored)
            )
        if not actionable:
            logger.debug(
                "Skipping non-actionable PR %s: no new head, review-request "
                "event, dismissed platform review, or force trigger was present",
                self._qualified_pr_identity(pr),
            )
        return actionable

    @staticmethod
    def _platform_review_actionable(pr: OpenPullRequest, stored: PullRequest) -> bool:
        if not pr.latest_review_dismissed or pr.latest_review_id is None:
            return False
        if stored.last_platform_review_id is None:
            return True
        if pr.latest_review_id > stored.last_platform_review_id:
            return True
        return (
            pr.latest_review_id == stored.last_platform_review_id
            and not stored.last_platform_review_dismissed
        )
