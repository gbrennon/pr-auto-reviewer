from pathlib import Path
from unittest.mock import MagicMock

import pytest

from pr_auto_reviewer.application.services.multi_phase_review_dependencies import (
    MultiPhaseReviewDependencies,
)
from pr_auto_reviewer.application.services.phase_run_outcome import _PhaseRunOutcome
from pr_auto_reviewer.application.services.review_attempt_runner import (
    ReviewAttemptRunner,
)
from pr_auto_reviewer.domain.exceptions.review_pause_requested_error import (
    ReviewPauseRequestedError,
)
from pr_auto_reviewer.domain.exceptions.review_verdict_error import ReviewVerdictError
from pr_auto_reviewer.domain.exceptions.unparseable_review_response_error import (
    UnparseableReviewResponseError,
)
from pr_auto_reviewer.domain.messages.commands.run_multi_phase_review_command import (
    RunMultiPhaseReviewCommand,
)
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.review_checkpoint import ReviewCheckpoint
from pr_auto_reviewer.domain.value_objects.review_execution_control import (
    ReviewExecutionControl,
)
from pr_auto_reviewer.domain.value_objects.review_finding_sufficiency import (
    ReviewFindingSufficiency,
)
from pr_auto_reviewer.domain.value_objects.review_pause_outcome import (
    ReviewPauseOutcome,
)
from pr_auto_reviewer.domain.value_objects.review_plan import ReviewPlan
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict
from tests.pr_auto_reviewer.application.services.fake_logger import FakeLoggerPort


class _NoopCommandBus:
    def register(self, command_type: type, handler: object) -> None:
        del command_type, handler

    def dispatch(self, command: object) -> object:
        del command
        return None


class TestReviewAttemptRunner:
    """Allow validated clean reviews while rejecting invalid review results."""

    def test_returns_valid_approved_review_without_findings(self) -> None:
        review = CodeReview(
            verdict=ReviewVerdict.APPROVED,
            reason="No issues found.",
            summary="The reviewed changes are clean.",
            model_used="test-model",
            items=[],
        )
        command = RunMultiPhaseReviewCommand(
            plan=ReviewPlan(phases=(), methodology="test"),
            repo_path=Path("/tmp/repo"),
            changed_files=[],
            model="test-model",
            review_session="test-session",
        )
        runner = ReviewAttemptRunner(
            MultiPhaseReviewDependencies(
                command_bus=MagicMock(),
                tool_factory=lambda _repo, _files, _base: MagicMock(),
                logger=FakeLoggerPort(),
                max_retries=1,
            )
        )

        result = runner.run(
            command,
            lambda *_args: _PhaseRunOutcome(review=review),
        )

        assert result is review
        assert result.verdict is ReviewVerdict.APPROVED
        assert result.items == []

    def test_retries_unparseable_full_attempt_without_fabricating_verdict(self) -> None:
        review = CodeReview(
            verdict=ReviewVerdict.APPROVED,
            reason="No issues found.",
            summary="The reviewed changes are clean.",
            model_used="test-model",
            items=[],
        )
        command = RunMultiPhaseReviewCommand(
            plan=ReviewPlan(phases=(), methodology="test"),
            repo_path=Path("/tmp/repo"),
            changed_files=[],
            model="test-model",
            review_session="test-session",
        )
        runner = ReviewAttemptRunner(
            MultiPhaseReviewDependencies(
                command_bus=MagicMock(),
                tool_factory=lambda _repo, _files, _base: MagicMock(),
                logger=FakeLoggerPort(),
                max_retries=2,
            )
        )
        callback = MagicMock(
            side_effect=[
                UnparseableReviewResponseError("no structured review"),
                _PhaseRunOutcome(review=review),
            ]
        )

        result = runner.run(command, callback)

        assert result is review
        assert callback.call_count == 2

    def test_exhausted_unparseable_attempts_fail_closed(self) -> None:
        command = RunMultiPhaseReviewCommand(
            plan=ReviewPlan(phases=(), methodology="test"),
            repo_path=Path("/tmp/repo"),
            changed_files=[],
            model="test-model",
            review_session="test-session",
        )
        runner = ReviewAttemptRunner(
            MultiPhaseReviewDependencies(
                command_bus=MagicMock(),
                tool_factory=lambda _repo, _files, _base: MagicMock(),
                logger=FakeLoggerPort(),
                max_retries=2,
            )
        )
        error = UnparseableReviewResponseError("no structured review")
        callback = MagicMock(side_effect=error)

        with pytest.raises(ReviewVerdictError, match="exhausted") as raised:
            runner.run(command, callback)

        assert callback.call_count == 2
        assert raised.value.__cause__ is error

    @staticmethod
    def _checkpoint(
        *,
        current_attempt: int = 0,
        feedback_round: int = 0,
    ) -> ReviewCheckpoint:
        return ReviewCheckpoint(
            schema_version=1,
            repository="owner/repo",
            pr_number=42,
            head_sha="abc123",
            review_session="saved-session",
            review_start_time="2026-12-16T00:00:00+00:00",
            active_elapsed_seconds=21.0,
            current_attempt=current_attempt,
            feedback_round=feedback_round,
            phase_name="phase",
            phase_index=0,
            completed_turn=1,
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
            next_resume_cycle=2,
            checkpoint_id="checkpoint-1",
        )

    @staticmethod
    def _pause_error(checkpoint: ReviewCheckpoint) -> ReviewPauseRequestedError:
        outcome = ReviewPauseOutcome(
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
        return ReviewPauseRequestedError(checkpoint, outcome)

    def test_pause_stops_full_attempt_retries_and_preserves_state(self) -> None:
        checkpoint = self._checkpoint(current_attempt=1)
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
        command = RunMultiPhaseReviewCommand(
            plan=ReviewPlan(phases=(), methodology="test"),
            repo_path=Path("/tmp/repo"),
            changed_files=[],
            model="test-model",
            review_session="new-session",
            execution_control=control,
        )
        error = self._pause_error(checkpoint)
        calls = 0

        def callback(_plan, _context, _feedback):
            nonlocal calls
            calls += 1
            raise error

        runner = ReviewAttemptRunner(
            MultiPhaseReviewDependencies(
                command_bus=_NoopCommandBus(),
                tool_factory=lambda _repo, _files, _base: object(),
                logger=FakeLoggerPort(),
                max_retries=3,
            )
        )

        with pytest.raises(ReviewPauseRequestedError) as raised:
            runner.run(command, callback)

        assert calls == 1
        assert raised.value.__cause__ is error
        assert raised.value.checkpoint.current_attempt == 1
        assert raised.value.checkpoint.feedback_round == 0
        assert raised.value.checkpoint.review_session == checkpoint.review_session

    def test_pause_stops_feedback_retries_and_preserves_round(self) -> None:
        checkpoint = self._checkpoint(feedback_round=1)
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
        command = RunMultiPhaseReviewCommand(
            plan=ReviewPlan(phases=(), methodology="test"),
            repo_path=Path("/tmp/repo"),
            changed_files=[],
            model="test-model",
            review_session="new-session",
            execution_control=control,
        )
        item = MagicMock()
        initial = _PhaseRunOutcome(
            review=CodeReview(
                verdict=ReviewVerdict.CHANGES_REQUESTED,
                reason="Partial result.",
                summary="One candidate was refuted.",
                model_used="test-model",
                items=[item],
            ),
            sufficiency=ReviewFindingSufficiency(
                accepted_count=1,
                invalid_count=0,
                refuted_count=1,
                coverage_gap_count=0,
            ),
        )
        error = self._pause_error(checkpoint)
        calls = 0

        def callback(_plan, _context, feedback):
            nonlocal calls
            calls += 1
            if not feedback:
                return _PhaseRunOutcome(
                    review=initial.review, sufficiency=initial.sufficiency
                )
            raise error

        runner = ReviewAttemptRunner(
            MultiPhaseReviewDependencies(
                command_bus=_NoopCommandBus(),
                tool_factory=lambda _repo, _files, _base: object(),
                logger=FakeLoggerPort(),
                max_retries=2,
                max_tries=2,
            )
        )

        with pytest.raises(ReviewPauseRequestedError) as raised:
            runner.run(command, callback)

        assert calls == 2
        assert raised.value.__cause__ is error
        assert raised.value.checkpoint.current_attempt == 0
        assert raised.value.checkpoint.feedback_round == 1
        assert raised.value.checkpoint.review_session == checkpoint.review_session

    def test_resume_starts_at_saved_attempt_and_clears_checkpoint_on_retry(
        self,
    ) -> None:
        checkpoint = self._checkpoint(current_attempt=1)
        control = ReviewExecutionControl(
            repository="owner/repo",
            pr_number=42,
            head_sha="abc123",
            review_start_time=checkpoint.review_start_time,
            poll_interval_seconds=10,
            threshold_seconds=20,
            current_cycle=2,
            checkpoint=checkpoint,
        )
        command = RunMultiPhaseReviewCommand(
            plan=ReviewPlan(phases=(), methodology="test"),
            repo_path=Path("/tmp/repo"),
            changed_files=[],
            model="test-model",
            review_session="new-session",
            execution_control=control,
        )
        review = CodeReview(
            verdict=ReviewVerdict.APPROVED,
            reason="No issues found.",
            summary="The reviewed changes are clean.",
            model_used="test-model",
            items=[],
        )
        logger = FakeLoggerPort()
        seen_checkpoints: list[ReviewCheckpoint | None] = []
        calls = 0

        def callback(_plan, context, _feedback):
            nonlocal calls
            calls += 1
            execution_control = context.execution_control
            seen_checkpoints.append(
                execution_control.checkpoint if execution_control is not None else None
            )
            if calls == 1:
                raise UnparseableReviewResponseError("retry")
            return _PhaseRunOutcome(review=review)

        runner = ReviewAttemptRunner(
            MultiPhaseReviewDependencies(
                command_bus=MagicMock(),
                tool_factory=lambda _repo, _files, _base: MagicMock(),
                logger=logger,
                max_retries=3,
            )
        )

        assert runner.run(command, callback) is review
        assert seen_checkpoints == [checkpoint, None]
        assert any("attempt 2/3" in message for _, message in logger.calls)

    def test_resume_starts_feedback_from_saved_round(self) -> None:
        checkpoint = self._checkpoint(feedback_round=1)
        control = ReviewExecutionControl(
            repository="owner/repo",
            pr_number=42,
            head_sha="abc123",
            review_start_time=checkpoint.review_start_time,
            poll_interval_seconds=10,
            threshold_seconds=20,
            current_cycle=2,
            checkpoint=checkpoint,
        )
        command = RunMultiPhaseReviewCommand(
            plan=ReviewPlan(phases=(), methodology="test"),
            repo_path=Path("/tmp/repo"),
            changed_files=[],
            model="test-model",
            review_session="new-session",
            execution_control=control,
        )
        item = MagicMock()
        initial = _PhaseRunOutcome(
            review=CodeReview(
                verdict=ReviewVerdict.CHANGES_REQUESTED,
                reason="Partial result.",
                summary="One candidate was refuted.",
                model_used="test-model",
                items=[item],
            ),
            sufficiency=ReviewFindingSufficiency(
                accepted_count=1,
                invalid_count=0,
                refuted_count=1,
                coverage_gap_count=0,
            ),
        )
        completed = _PhaseRunOutcome(
            review=CodeReview(
                verdict=ReviewVerdict.CHANGES_REQUESTED,
                reason="Verified result.",
                summary="The candidate is grounded.",
                model_used="test-model",
                items=[item],
            ),
        )
        feedbacks: list[str] = []
        feedback_checkpoints: list[ReviewCheckpoint | None] = []
        responses = iter((initial, completed))

        def callback(_plan, context, feedback):
            if feedback:
                feedbacks.append(feedback)
                execution_control = context.execution_control
                feedback_checkpoints.append(
                    execution_control.checkpoint
                    if execution_control is not None
                    else None
                )
            return next(responses)

        runner = ReviewAttemptRunner(
            MultiPhaseReviewDependencies(
                command_bus=MagicMock(),
                tool_factory=lambda _repo, _files, _base: MagicMock(),
                logger=FakeLoggerPort(),
                max_retries=1,
                max_tries=2,
            )
        )

        assert runner.run(command, callback) is completed.review
        assert len(feedbacks) == 1
        assert "Attempt #2" in feedbacks[0]
        assert "Reported: 2" in feedbacks[0]
        assert "Previous verdict:" in feedbacks[0]
        assert feedback_checkpoints == [None]
