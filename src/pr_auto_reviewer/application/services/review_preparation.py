"""Preparation phase for a pull-request review."""

from __future__ import annotations

import time

from pr_auto_reviewer.application.ports.outbound.token_verifier_port import (
    TokenVerifierPort,
)
from pr_auto_reviewer.domain.entities.pull_request import PullRequest
from pr_auto_reviewer.domain.exceptions.empty_diff_error import EmptyDiffError
from pr_auto_reviewer.domain.messages.commands.review_pull_request_command import (
    ReviewPullRequestCommand,
)
from pr_auto_reviewer.domain.services.review_eligibility import ReviewEligibility
from pr_auto_reviewer.domain.services.review_history_policy import (
    ReviewHistoryPolicy,
)
from pr_auto_reviewer.domain.value_objects.pull_request_diff import (
    PullRequestDiff,
)

from .prepared_review import PreparedReview
from .review_audit import ReviewAudit
from .review_pull_request_service import ReviewPullRequestDependencies


class ReviewPreparation:
    """Load review evidence and construct the composed model context."""

    def __init__(
        self,
        dependencies: ReviewPullRequestDependencies,
        history_policy: ReviewHistoryPolicy,
    ) -> None:
        self._dependencies = dependencies
        self._history_policy = history_policy
        self._eligibility = ReviewEligibility()
        self._audit = ReviewAudit(dependencies.command_bus, history_policy)

    def prepare(
        self, command: ReviewPullRequestCommand, pr: PullRequest
    ) -> PreparedReview:
        """Prepare a review or persist metadata when the PR is already handled."""
        sha = str(command.head_sha.value[:7]) if command.head_sha else "none"
        self._dependencies.logger.info(
            f"Starting review for PR {command.pr_id} "
            f"(SHA: {sha}, force={command.force})"
        )
        if not self._eligibility.check(command, pr):
            return self._skip(command, pr, sha)
        verifier = self._dependencies.token_verifier
        if verifier is not None and not verifier.can_review(command.pr_id):
            self._dependencies.logger.info(
                "Skipping review for "
                f"{command.pr_id.repository} because a required API capability "
                "is suspended"
            )
            return PreparedReview(pr, False, 0.0)
        return self._prepare_eligible(command, pr, verifier)

    def _skip(
        self, command: ReviewPullRequestCommand, pr: PullRequest, sha: str
    ) -> PreparedReview:
        self._dependencies.logger.info(
            f"PR {command.pr_id} already reviewed at SHA {sha}, skipping"
        )
        if command.review_request_event_id is not None:
            pr = pr.record_review_request_event(command.review_request_event_id)
        if command.latest_review_id is not None:
            pr = pr.record_platform_review(
                command.latest_review_id, command.latest_review_dismissed
            )
        self._dependencies.pr_repository.save(pr)
        return PreparedReview(pr, False, 0.0)

    def _prepare_eligible(
        self,
        command: ReviewPullRequestCommand,
        pr: PullRequest,
        verifier: TokenVerifierPort | None,
    ) -> PreparedReview:
        started_at = time.perf_counter()
        if verifier is not None:
            verifier.verify(command.pr_id)
        diff = self._fetch_diff(command)
        audit_result = self._audit.audit(pr, diff)
        description = self._history_policy.augment_description(
            command.description, pr
        )
        composed = self._dependencies.review_context_factory.build(
            command.pr_id,
            diff,
            pr_title=command.title,
            pr_description=description,
            target_branch=command.target_branch,
        )
        return PreparedReview(
            pr,
            True,
            started_at,
            diff,
            audit_result,
            composed,
            self._dependencies.command_bus is not None
            and self._dependencies.plan is not None
            and diff.clone_path is not None,
        )

    def _fetch_diff(self, command: ReviewPullRequestCommand) -> PullRequestDiff:
        self._dependencies.logger.debug(
            f"Fetching diff for PR {command.pr_id}"
        )
        diff = self._dependencies.changeset_fetcher.fetch(
            command.pr_id, command.head_sha
        )
        if not diff.diff_content.strip():
            raise EmptyDiffError(f"Empty diff for {command.pr_id} at {command.head_sha}")
        self._dependencies.logger.info(
            f"Diff fetched: {len(diff.diff_content)} chars, "
            f"{len(diff.file_contents)} file(s) with contents"
        )
        self._dependencies.logger.debug(
            f"Files with full contents: {diff.changed_paths or '(none)'}"
        )
        return diff
