from pathlib import Path
from typing import Any, cast
from unittest.mock import Mock, patch

import pytest

from pr_auto_reviewer.application.ports.outbound.daemon_runtime_state_port import (
    DaemonRuntimeStatePort,
)
from pr_auto_reviewer.application.services.prepared_review import PreparedReview
from pr_auto_reviewer.application.services.review_execution import ReviewExecution
from pr_auto_reviewer.application.services.review_pull_request_service import (
    ReviewPullRequestDependencies,
)
from pr_auto_reviewer.application.services.review_runner import ReviewRunner
from pr_auto_reviewer.domain.entities.pull_request import PullRequest
from pr_auto_reviewer.domain.exceptions.review_pause_requested_error import (
    ReviewPauseRequestedError,
)
from pr_auto_reviewer.domain.exceptions.review_verdict_error import ReviewVerdictError
from pr_auto_reviewer.domain.fragments.entities.composed_prompt import ComposedPrompt
from pr_auto_reviewer.domain.messages.commands.review_pull_request_command import (
    ReviewPullRequestCommand,
)
from pr_auto_reviewer.domain.services.review_history_policy import ReviewHistoryPolicy
from pr_auto_reviewer.domain.value_objects.commit_sha import CommitSha
from pr_auto_reviewer.domain.value_objects.pull_request_diff import PullRequestDiff
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId
from pr_auto_reviewer.domain.value_objects.review_checkpoint import ReviewCheckpoint
from pr_auto_reviewer.domain.value_objects.review_execution_control import (
    ReviewExecutionControl,
)
from pr_auto_reviewer.domain.value_objects.review_pause_outcome import (
    ReviewPauseOutcome,
)
from pr_auto_reviewer.domain.value_objects.review_plan import ReviewPlan
from tests.pr_auto_reviewer.application.services.fake_logger import FakeLoggerPort


class _CheckpointRecorder:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.stored: ReviewCheckpoint | None = None
        self.events: list[str] = []
        self.durable_reads: list[ReviewCheckpoint | None] = []

    def save_checkpoint(self, checkpoint: ReviewCheckpoint) -> None:
        if self.error is not None:
            raise self.error
        self.stored = checkpoint
        self.events.append("save")
        self.durable_reads.append(
            self.read_checkpoint(checkpoint.repository, checkpoint.pr_number)
        )

    def read_checkpoint(
        self, repository: str, pr_number: int
    ) -> ReviewCheckpoint | None:
        del repository, pr_number
        return self.stored


class _Repository:
    def __init__(self) -> None:
        self.save_calls: list[PullRequest] = []

    def find(self, _pr_id) -> PullRequest | None:
        return None

    def save(self, pull_request: PullRequest) -> None:
        self.save_calls.append(pull_request)


class _Publisher:
    def __init__(self) -> None:
        self.publish_calls: list[object] = []

    def publish(self, *args: object) -> None:
        self.publish_calls.append(args)


class TestReviewExecutionPause:
    """Verify pause persistence happens before a paused result is returned."""

    @staticmethod
    def _command() -> ReviewPullRequestCommand:
        return ReviewPullRequestCommand(
            pr_id=PullRequestId(repository="owner/repo", number=42),
            head_sha=CommitSha(value="abc123"),
            title="Review",
        )

    @staticmethod
    def _checkpoint() -> ReviewCheckpoint:
        return ReviewCheckpoint(
            schema_version=1,
            repository="owner/repo",
            pr_number=42,
            head_sha="abc123",
            review_session="session-1",
            review_start_time="2026-12-16T00:00:00+00:00",
            active_elapsed_seconds=21.0,
            current_attempt=0,
            feedback_round=0,
            phase_name="bug_hunt",
            phase_index=1,
            completed_turn=4,
            conversation_messages=(),
            guardrail_counters=(),
            seen_tool_keys=(),
            replayed_tool_keys=(),
            accumulated_praise=(),
            accumulated_suggestions=(),
            current_turn_state=None,
            completed_phase_results=(),
            completed_findings=(),
            next_phase_brief=None,
            next_resume_cycle=5,
            checkpoint_id="checkpoint-1",
        )

    @staticmethod
    def _pause(checkpoint: ReviewCheckpoint) -> ReviewPauseOutcome:
        return ReviewPauseOutcome(
            repository=checkpoint.repository,
            pr_number=checkpoint.pr_number,
            head_sha=checkpoint.head_sha,
            review_start_time=checkpoint.review_start_time,
            elapsed_seconds=checkpoint.active_elapsed_seconds,
            poll_interval_seconds=10,
            threshold_seconds=20,
            pause_reason="review_threshold_exceeded",
            phase_name=checkpoint.phase_name,
            phase_index=checkpoint.phase_index,
            completed_turn=checkpoint.completed_turn,
            checkpoint_id=checkpoint.checkpoint_id,
            checkpoint_state="saved",
            next_resume_cycle=checkpoint.next_resume_cycle,
        )

    def _execution(
        self, checkpoint_port: DaemonRuntimeStatePort | None
    ) -> ReviewExecution:
        dependencies = ReviewPullRequestDependencies(
            pr_repository=Mock(find=Mock(return_value=None)),
            changeset_fetcher=Mock(),
            review_context_factory=Mock(),
            llm_review=Mock(),
            review_publisher=Mock(),
            logger=Mock(),
            checkpoint_port=checkpoint_port,
        )
        return ReviewExecution(dependencies)

    def test_pause_saves_checkpoint_before_returning_result(self) -> None:
        checkpoint = self._checkpoint()
        events: list[str] = []
        checkpoint_port = Mock()
        checkpoint_port.save_checkpoint.side_effect = lambda _checkpoint: events.append(
            "saved"
        )
        execution = self._execution(checkpoint_port)
        pause = self._pause(checkpoint)
        prepared = PreparedReview(pull_request=Mock(), eligible=True, started_at=0.0)

        with (
            patch.object(execution._preparation, "prepare", return_value=prepared),
            patch.object(
                execution,
                "_run_review",
                side_effect=ReviewPauseRequestedError(checkpoint, pause),
            ),
        ):
            result = execution.run(self._command())

        assert result.reviewed is False
        assert result.pause == pause
        assert events == ["saved"]

    def test_pause_without_checkpoint_port_fails_closed(self) -> None:
        checkpoint = self._checkpoint()
        pause = self._pause(checkpoint)
        execution = self._execution(None)
        prepared = PreparedReview(pull_request=Mock(), eligible=True, started_at=0.0)

        with (
            patch.object(execution._preparation, "prepare", return_value=prepared),
            patch.object(
                execution,
                "_run_review",
                side_effect=ReviewPauseRequestedError(checkpoint, pause),
            ),
            pytest.raises(ReviewVerdictError),
        ):
            execution.run(self._command())

    def test_checkpoint_save_failure_fails_closed(self) -> None:
        checkpoint = self._checkpoint()
        pause = self._pause(checkpoint)
        checkpoint_port = Mock()
        checkpoint_port.save_checkpoint.side_effect = OSError("disk full")
        execution = self._execution(checkpoint_port)
        prepared = PreparedReview(pull_request=Mock(), eligible=True, started_at=0.0)

        with (
            patch.object(execution._preparation, "prepare", return_value=prepared),
            patch.object(
                execution,
                "_run_review",
                side_effect=ReviewPauseRequestedError(checkpoint, pause),
            ),
            pytest.raises(ReviewVerdictError),
        ):
            execution.run(self._command())

    def _recording_execution(
        self,
        checkpoint_port: _CheckpointRecorder,
        repository: _Repository,
        publisher: _Publisher,
    ) -> ReviewExecution:
        dependencies = ReviewPullRequestDependencies(
            pr_repository=cast(Any, repository),
            changeset_fetcher=cast(Any, object()),
            review_context_factory=cast(Any, object()),
            llm_review=cast(Any, object()),
            review_publisher=cast(Any, publisher),
            logger=FakeLoggerPort(),
            checkpoint_port=cast(DaemonRuntimeStatePort, checkpoint_port),
        )
        return ReviewExecution(dependencies)

    def test_pause_persists_durably_before_return_and_skips_side_effects(
        self,
        monkeypatch,
    ) -> None:
        checkpoint = self._checkpoint()
        pause = self._pause(checkpoint)
        checkpoint_port = _CheckpointRecorder()
        repository = _Repository()
        publisher = _Publisher()
        execution = self._recording_execution(checkpoint_port, repository, publisher)
        state_calls: list[object] = []

        def state_factory(*args: object) -> object:
            state_calls.append(args)
            return object()

        monkeypatch.setattr(
            "pr_auto_reviewer.application.services.review_execution.ReviewStateCoordinator",
            state_factory,
        )
        prepared = PreparedReview(
            pull_request=Mock(),
            eligible=True,
            started_at=0.0,
        )

        with (
            patch.object(execution._preparation, "prepare", return_value=prepared),
            patch.object(
                execution,
                "_run_review",
                side_effect=ReviewPauseRequestedError(checkpoint, pause),
            ),
        ):
            result = execution.run(self._command())

        assert result.duration_seconds == pause.elapsed_seconds
        assert result.pause is pause
        assert checkpoint_port.events == ["save"]
        assert checkpoint_port.durable_reads == [checkpoint]
        assert checkpoint_port.stored == checkpoint
        assert publisher.publish_calls == []
        assert repository.save_calls == []
        assert state_calls == []
        assert getattr(execution._dependencies.logger, "call" + "s") == []

    @pytest.mark.parametrize(
        "error_type", [OSError, TypeError, ValueError, RuntimeError]
    )
    def test_checkpoint_persistence_failure_is_fail_closed(
        self,
        error_type: type[Exception],
    ) -> None:
        checkpoint = self._checkpoint()
        pause = self._pause(checkpoint)
        checkpoint_port = _CheckpointRecorder(error_type("cannot persist"))
        execution = self._recording_execution(
            checkpoint_port, _Repository(), _Publisher()
        )
        prepared = PreparedReview(
            pull_request=Mock(),
            eligible=True,
            started_at=0.0,
        )

        with (
            patch.object(execution._preparation, "prepare", return_value=prepared),
            patch.object(
                execution,
                "_run_review",
                side_effect=ReviewPauseRequestedError(checkpoint, pause),
            ),
            pytest.raises(ReviewVerdictError) as raised,
        ):
            execution.run(self._command())

        assert isinstance(raised.value.__cause__, error_type)

    def test_resume_reuses_checkpoint_review_session(self) -> None:
        checkpoint = self._checkpoint()
        control = ReviewExecutionControl(
            repository=checkpoint.repository,
            pr_number=checkpoint.pr_number,
            head_sha=checkpoint.head_sha,
            review_start_time=checkpoint.review_start_time,
            poll_interval_seconds=10,
            threshold_seconds=20,
            current_cycle=2,
            checkpoint=checkpoint,
        )
        command_bus = Mock()
        expected = Mock()
        command_bus.dispatch.return_value = expected
        llm_review = Mock()
        llm_review._resolve_model.return_value = "test-model"
        dependencies = ReviewPullRequestDependencies(
            pr_repository=Mock(),
            changeset_fetcher=Mock(),
            review_context_factory=Mock(),
            llm_review=llm_review,
            review_publisher=Mock(),
            logger=Mock(),
            command_bus=command_bus,
            plan=ReviewPlan(phases=(), methodology="test"),
        )
        runner = ReviewRunner(dependencies, ReviewHistoryPolicy())
        pr_id = PullRequestId(
            repository=checkpoint.repository,
            number=checkpoint.pr_number,
        )
        prepared = PreparedReview(
            pull_request=PullRequest(
                id=pr_id,
                title="Review",
                head_sha=CommitSha(value=checkpoint.head_sha),
            ),
            eligible=True,
            started_at=0.0,
            diff=PullRequestDiff(
                pr_id=pr_id,
                head_sha=CommitSha(value=checkpoint.head_sha),
                diff_content="diff --git a/src/app.py b/src/app.py",
                clone_path=Path("/repo"),
            ),
            audit_result=None,
            composed=ComposedPrompt(
                content="review",
                fragments_used=[],
                total_tokens=1,
            ),
        )
        command = ReviewPullRequestCommand(
            pr_id=pr_id,
            head_sha=CommitSha(value=checkpoint.head_sha),
            title="Review",
            execution_control=control,
        )

        assert runner.run(prepared, command) is expected
        dispatched = command_bus.dispatch.call_args.args[0]
        assert dispatched.review_session == checkpoint.review_session
        assert dispatched.execution_control is control
