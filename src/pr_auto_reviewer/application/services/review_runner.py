"""Dispatch a prepared review through single-turn or multi-phase ports."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from pr_auto_reviewer.application.ports.outbound.command_bus_port import CommandBusPort
from pr_auto_reviewer.domain.entities.pull_request import PullRequest
from pr_auto_reviewer.domain.messages.commands.review_pull_request_command import (
    ReviewPullRequestCommand,
)
from pr_auto_reviewer.domain.messages.commands.run_multi_phase_review_command import (
    RunMultiPhaseReviewCommand,
)
from pr_auto_reviewer.domain.services.review_history_policy import ReviewHistoryPolicy
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.pull_request_diff import PullRequestDiff
from pr_auto_reviewer.domain.value_objects.review_audit_result import ReviewAuditResult
from pr_auto_reviewer.domain.value_objects.review_plan import ReviewPlan

from .prepared_review import PreparedReview
from .review_pull_request_service import ReviewPullRequestDependencies


class ReviewRunner:
    """Run either the configured multi-phase or single-turn review path."""

    def __init__(
        self,
        dependencies: ReviewPullRequestDependencies,
        history_policy: ReviewHistoryPolicy,
    ) -> None:
        self._dependencies = dependencies
        self._history_policy = history_policy

    def run(
        self, prepared: PreparedReview, command: ReviewPullRequestCommand
    ) -> CodeReview:
        """Run the configured review flow and return its structured result."""
        diff = cast(PullRequestDiff, prepared.diff)
        composed = cast(Any, prepared.composed)
        if (
            self._dependencies.command_bus is None
            or self._dependencies.plan is None
            or diff.clone_path is None
        ):
            return self._single_turn(composed)
        return self._multi_phase(
            command, diff, prepared.pull_request, prepared.audit_result
        )

    def _single_turn(self, composed: Any) -> CodeReview:
        self._dependencies.logger.info(
            "Sending composed prompt to LLM for single-turn review..."
        )
        review = self._dependencies.llm_review.review_prompt(composed)
        self._dependencies.logger.info(
            f"LLM review complete: verdict={review.verdict.value}, "
            f"items={len(review.items)}, "
            f"summary_len={len(review.summary) if review.summary else 0}"
        )
        return review

    def _multi_phase(
        self,
        command: ReviewPullRequestCommand,
        diff: PullRequestDiff,
        pr: PullRequest,
        audit: ReviewAuditResult | None,
    ) -> CodeReview:
        command_bus = cast(CommandBusPort, self._dependencies.command_bus)
        plan = cast(ReviewPlan, self._dependencies.plan)
        repo_path = cast(Path, diff.clone_path)
        changed_files = diff.changed_paths
        base_sha = str(diff.base_sha) if diff.base_sha is not None else ""
        prior = audit or ReviewAuditResult()
        self._dependencies.logger.info(
            f"Dispatching multi-phase review for {command.pr_id} "
            f"(changed files: {', '.join(changed_files) or '(none)'})"
        )
        return command_bus.dispatch(
            RunMultiPhaseReviewCommand(
                plan=plan,
                repo_path=repo_path,
                changed_files=changed_files,
                model=self._model_name(),
                review_session=self._review_session(command),
                base_sha=base_sha,
                existing_item_ids=self._history_policy.historical_ids(pr),
                prior_items=list(prior.items),
                prior_suggestions=list(prior.suggestions),
                execution_control=command.execution_control,
            )
        )

    def _model_name(self) -> str:
        resolver = getattr(self._dependencies.llm_review, "_resolve_model", None)
        raw_model = resolver() if callable(resolver) else ""
        return raw_model.strip() if isinstance(raw_model, str) else ""

    def _review_session(self, command: ReviewPullRequestCommand) -> str:
        if command.review_session:
            return command.review_session
        control = command.execution_control
        checkpoint = control.checkpoint if control is not None else None
        if (
            checkpoint is not None
            and checkpoint.repository == command.pr_id.repository
            and checkpoint.pr_number == command.pr_id.number
            and checkpoint.head_sha == str(command.head_sha)
        ):
            return checkpoint.review_session
        current = (
            self._dependencies.clock.now()
            if self._dependencies.clock is not None
            else datetime.now(UTC)
        )
        return current.strftime("%Y%m%d_%H%M%S")
