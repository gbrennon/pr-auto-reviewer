"""Sequence the pull-request review use case collaborators."""

from __future__ import annotations

import time
from dataclasses import replace
from datetime import UTC, datetime
from typing import cast

from pr_auto_reviewer.domain.entities.pull_request import PullRequest
from pr_auto_reviewer.domain.exceptions.review_budget_exhausted_error import (
    ReviewBudgetExhaustedError,
)
from pr_auto_reviewer.domain.exceptions.review_pause_requested_error import (
    ReviewPauseRequestedError,
)
from pr_auto_reviewer.domain.exceptions.review_verdict_error import ReviewVerdictError
from pr_auto_reviewer.domain.messages.commands.review_pull_request_command import (
    ReviewPullRequestCommand,
)
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.pull_request_diff import PullRequestDiff
from pr_auto_reviewer.domain.value_objects.review_execution_result import (
    ReviewExecutionResult,
)
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict

from ...domain.services.blocking_review_policy import BlockingReviewPolicy
from ...domain.services.review_history_policy import ReviewHistoryPolicy
from .prepared_review import PreparedReview
from .review_preparation import ReviewPreparation
from .review_publication import ReviewPublication
from .review_pull_request_service import ReviewPullRequestDependencies
from .review_result_enricher import ReviewResultEnricher
from .review_runner import ReviewRunner
from .review_state_coordinator import ReviewStateCoordinator


class ReviewExecution:
    """Coordinate one complete pull-request review execution."""

    def __init__(self, dependencies: ReviewPullRequestDependencies) -> None:
        history_policy = ReviewHistoryPolicy()
        self._dependencies = dependencies
        self._history_policy = history_policy
        self._blocking_policy = BlockingReviewPolicy()
        self._preparation = ReviewPreparation(dependencies, history_policy)
        self._runner = ReviewRunner(dependencies, history_policy)
        self._enricher = ReviewResultEnricher()
        self._publication = ReviewPublication(
            dependencies.review_publisher, dependencies.logger
        )

    def run(self, command: ReviewPullRequestCommand) -> ReviewExecutionResult:
        """Run preparation, review, enrichment, state, publication, and persistence."""
        command = self._with_review_session(command)
        pr = self._dependencies.pr_repository.find(command.pr_id)
        if pr is None:
            pr = PullRequest(
                id=command.pr_id,
                title=command.title,
                head_sha=command.head_sha,
            )
        prepared = self._preparation.prepare(command, pr)
        if not prepared.eligible:
            return ReviewExecutionResult(reviewed=False, duration_seconds=None)
        try:
            review = self._run_review(prepared, command)
            diff = cast(PullRequestDiff, prepared.diff)
            review = self._enricher.enrich(review, diff)
            state = ReviewStateCoordinator(
                self._history_policy,
                self._blocking_policy,
                prepared.review_contains_audit,
            )
            pr, review = state.apply(
                prepared.pull_request, review, prepared.audit_result, command
            )
            if not review.items and review.verdict is not ReviewVerdict.APPROVED:
                raise ReviewVerdictError(
                    "Review completed without findings; no publishable review exists."
                )
        except ReviewPauseRequestedError as exc:
            if self._dependencies.checkpoint_port is None:
                raise ReviewVerdictError(
                    "Review pause could not be persisted safely.",
                    duration_seconds=exc.outcome.elapsed_seconds,
                ) from exc
            try:
                self._dependencies.checkpoint_port.save_checkpoint(exc.checkpoint)
            except Exception as persist_error:
                raise ReviewVerdictError(
                    "Review pause could not be persisted safely.",
                    duration_seconds=exc.outcome.elapsed_seconds,
                ) from persist_error
            return ReviewExecutionResult(
                reviewed=False,
                duration_seconds=exc.outcome.elapsed_seconds,
                pause=exc.outcome,
            )
        except ReviewBudgetExhaustedError as exc:
            raise ReviewVerdictError(
                "Review budget exhausted without a publishable verdict.",
                duration_seconds=time.perf_counter() - prepared.started_at,
            ) from exc
        except ReviewVerdictError as exc:
            if exc.duration_seconds is None:
                raise ReviewVerdictError(
                    str(exc),
                    duration_seconds=time.perf_counter() - prepared.started_at,
                ) from exc
            raise
        pr = self._publication.publish_and_record(command, review, diff, pr)
        self._dependencies.pr_repository.save(pr)
        self._log_complete(command, review)
        duration = time.perf_counter() - prepared.started_at
        return ReviewExecutionResult(reviewed=True, duration_seconds=duration)

    def _with_review_session(
        self,
        command: ReviewPullRequestCommand,
    ) -> ReviewPullRequestCommand:
        """Attach one stable session identity to the complete review flow."""
        if command.review_session:
            return command
        control = command.execution_control
        checkpoint = control.checkpoint if control is not None else None
        if (
            checkpoint is not None
            and checkpoint.repository == command.pr_id.repository
            and checkpoint.pr_number == command.pr_id.number
            and checkpoint.head_sha == str(command.head_sha)
        ):
            session = checkpoint.review_session
        elif control is not None:
            session = control.review_start_time
        else:
            clock = getattr(self._dependencies, "clock", None)
            current = clock.now() if clock is not None else datetime.now(UTC)
            session = current.strftime("%Y%m%d_%H%M%S")
        return replace(command, review_session=session)

    def _run_review(
        self, prepared: PreparedReview, command: ReviewPullRequestCommand
    ) -> CodeReview:
        if prepared.composed is None:
            raise RuntimeError("Review preparation did not create a composed prompt")
        return self._runner.run(prepared, command)

    def _log_complete(self, command: ReviewPullRequestCommand, review) -> None:
        self._dependencies.logger.debug(
            f"REVIEW COMPLETE | pr={command.pr_id} "
            f"verdict={review.verdict.value} items={len(review.items)} "
            f"summary='{(review.summary or '')[:80]}'"
        )
