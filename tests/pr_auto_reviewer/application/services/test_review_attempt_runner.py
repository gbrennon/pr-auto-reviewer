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

    def test_coverage_only_feedback_does_not_require_invented_findings(self) -> None:
        initial_review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="Coverage was incomplete.",
            summary="Some changed files were not inspected.",
            model_used="test-model",
            items=[],
        )
        approved_review = CodeReview(
            verdict=ReviewVerdict.APPROVED,
            reason="No issues found.",
            summary="All required files were inspected.",
            model_used="test-model",
            items=[],
        )
        initial_outcome = _PhaseRunOutcome(
            review=initial_review,
            sufficiency=ReviewFindingSufficiency(
                accepted_count=0,
                invalid_count=0,
                refuted_count=0,
                coverage_gap_count=2,
            ),
        )
        feedback: list[str] = []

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
                max_tries=2,
            )
        )

        def callback(*args: object) -> _PhaseRunOutcome:
            if len(args) == 3 and args[2]:
                feedback.append(str(args[2]))
                return _PhaseRunOutcome(review=approved_review)
            return initial_outcome

        result = runner.run(command, callback)

        assert result is approved_review
        assert len(feedback) == 1
        assert "coverage gaps" in feedback[0]
        assert "must include at least one published" not in feedback[0]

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
        callback = MagicMock(
            side_effect=UnparseableReviewResponseError("no structured review")
        )

        with pytest.raises(ReviewVerdictError, match="exhausted"):
            runner.run(command, callback)
