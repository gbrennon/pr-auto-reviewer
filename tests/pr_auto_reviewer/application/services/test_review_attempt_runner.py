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
