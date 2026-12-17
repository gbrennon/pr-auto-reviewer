"""ReviewEligibility — domain policy for pull-request review execution."""

from __future__ import annotations

from pr_auto_reviewer.domain.entities.pull_request import PullRequest
from pr_auto_reviewer.domain.messages.commands.review_pull_request_command import (
    ReviewPullRequestCommand,
)


class ReviewEligibility:
    """Determine whether a pull request needs a new review."""

    def check(self, command: ReviewPullRequestCommand, pr: PullRequest) -> bool:
        """Return true for force, new-event, dismissed-review, or new-SHA runs."""
        if command.force:
            return True
        if self._has_new_review_request(command, pr):
            return True
        if self._has_dismissed_review(command, pr):
            return True
        if self._has_matching_checkpoint(command):
            return True
        return pr.needs_review(command.head_sha)

    @staticmethod
    def _has_matching_checkpoint(command: ReviewPullRequestCommand) -> bool:
        control = command.execution_control
        checkpoint = control.checkpoint if control is not None else None
        return (
            checkpoint is not None
            and checkpoint.repository == command.pr_id.repository
            and checkpoint.pr_number == command.pr_id.number
            and checkpoint.head_sha == str(command.head_sha)
        )

    def _has_new_review_request(
        self, command: ReviewPullRequestCommand, pr: PullRequest
    ) -> bool:
        return (
            command.review_request_event_id is not None
            and command.review_request_event_id > (pr.last_review_request_event_id or 0)
        )

    def _has_dismissed_review(
        self, command: ReviewPullRequestCommand, pr: PullRequest
    ) -> bool:
        if not command.latest_review_dismissed or command.latest_review_id is None:
            return False
        return self._is_new_dismissed_review(command, pr)

    def _is_new_dismissed_review(
        self, command: ReviewPullRequestCommand, pr: PullRequest
    ) -> bool:
        latest_id = command.latest_review_id
        if latest_id is None:
            return False
        previous_id = pr.last_platform_review_id
        return (
            previous_id is None
            or latest_id > previous_id
            or latest_id == previous_id
            and not pr.last_platform_review_dismissed
        )
