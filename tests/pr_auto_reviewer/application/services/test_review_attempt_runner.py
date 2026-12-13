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
from pr_auto_reviewer.domain.exceptions.max_turns_exceeded_error import (
    MaxTurnsExceededError,
)
from pr_auto_reviewer.domain.exceptions.review_budget_exhausted_error import (
    ReviewBudgetExhaustedError,
)
from pr_auto_reviewer.domain.exceptions.review_verdict_error import ReviewVerdictError
from pr_auto_reviewer.domain.exceptions.unparseable_review_response_error import (
    UnparseableReviewResponseError,
)
from pr_auto_reviewer.domain.messages.commands.run_multi_phase_review_command import (
    RunMultiPhaseReviewCommand,
)
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.review_finding_sufficiency import (
    ReviewFindingSufficiency,
)
from pr_auto_reviewer.domain.value_objects.review_plan import ReviewPlan
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict
from tests.pr_auto_reviewer.application.services.fake_logger import FakeLoggerPort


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
                max_review_attempts=1,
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
                max_review_attempts=2,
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
                max_review_attempts=2,
            )
        )
        callback = MagicMock(
            side_effect=UnparseableReviewResponseError("no structured review")
        )

        with pytest.raises(ReviewVerdictError, match="exhausted"):
            runner.run(command, callback)

    def test_propagates_phase_budget_exhaustion_without_valid_result(self) -> None:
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
                max_review_attempts=2,
                max_conversations=1,
            )
        )
        calls: list[tuple] = []

        def callback(*args):
            calls.append(args)
            raise ReviewBudgetExhaustedError("phase budget exhausted")

        with pytest.raises(ReviewBudgetExhaustedError):
            runner.run(command, callback)

        assert len(calls) == 1
        assert len(calls[0]) == 4
        assert calls[0][2] == ""

    def test_full_and_feedback_attempts_share_one_budget(self) -> None:
        review = CodeReview(
            verdict=ReviewVerdict.APPROVED,
            reason="No issues found.",
            summary="The reviewed changes are clean.",
            model_used="test-model",
            items=[],
        )
        initial = _PhaseRunOutcome(
            review=review,
            sufficiency=ReviewFindingSufficiency(
                accepted_count=0,
                invalid_count=0,
                refuted_count=0,
                coverage_gap_count=1,
            ),
        )
        completed = _PhaseRunOutcome(review=review)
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
                max_review_attempts=2,
                max_feedback_attempts=2,
                max_conversations=3,
            )
        )
        calls: list[tuple] = []

        def callback(*args):
            calls.append(args)
            args[3].reserve_conversation()
            if len(calls) == 1:
                return initial
            if len(calls) == 2:
                raise MaxTurnsExceededError("feedback attempt exhausted")
            return completed

        result = runner.run(command, callback)

        assert result is review
        assert len(calls) == 3
        assert all(len(call) == 4 for call in calls)
        assert calls[0][3] is calls[1][3] is calls[2][3]
        assert calls[2][3].conversations_started == 3
        assert all(len(call) == 4 for call in calls)
        assert calls[0][3] is calls[1][3] is calls[2][3]
        assert calls[2][3].conversations_started == 3

    def test_feedback_exhaustion_fails_closed_without_publishing_best_items(self) -> None:
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="A finding needs correction.",
            summary="The change contains an unresolved issue.",
            model_used="test-model",
            items=[object()],
        )
        initial = _PhaseRunOutcome(
            review=review,
            sufficiency=ReviewFindingSufficiency(
                accepted_count=1,
                invalid_count=0,
                refuted_count=1,
                coverage_gap_count=0,
            ),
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
                max_phase_attempts=1,
                max_review_attempts=1,
                max_feedback_attempts=1,
            )
        )
        callback = MagicMock(
            side_effect=[
                initial,
                UnparseableReviewResponseError("feedback was not structured"),
            ]
        )

        with pytest.raises(ReviewVerdictError, match="inconclusive"):
            runner.run(command, callback)

        assert callback.call_count == 2

    def test_continuation_preserves_attempt_limits_and_shared_budget(self) -> None:
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="A finding needs correction.",
            summary="The change contains an unresolved issue.",
            model_used="test-model",
            items=[],
        )
        initial = _PhaseRunOutcome(
            review=review,
            sufficiency=ReviewFindingSufficiency(
                accepted_count=1,
                invalid_count=0,
                refuted_count=1,
                coverage_gap_count=0,
            ),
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
                max_conversations=3,
                max_review_attempts=2,
                max_feedback_attempts=1,
            )
        )
        observed_started: list[int] = []

        def callback(*args):
            budget = args[3]
            observed_started.append(budget.conversations_started)
            budget.reserve_conversation()
            if len(observed_started) == 1:
                raise UnparseableReviewResponseError("full attempt was unparseable")
            if len(observed_started) == 2:
                return initial
            raise UnparseableReviewResponseError("feedback was unparseable")

        with pytest.raises(ReviewVerdictError, match="inconclusive"):
            runner.run(command, callback)

        assert observed_started == [0, 1, 2]
