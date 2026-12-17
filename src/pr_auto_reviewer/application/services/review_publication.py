"""Review publication and immutable pull-request recording."""

from __future__ import annotations

import time

from pr_auto_reviewer.application.ports.outbound.review_publisher_port import (
    ReviewPublisherPort,
)
from pr_auto_reviewer.domain.entities.pull_request import PullRequest
from pr_auto_reviewer.domain.messages.commands.review_pull_request_command import (
    ReviewPullRequestCommand,
)
from pr_auto_reviewer.domain.ports.logger_port import LoggerPort
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.pull_request_diff import PullRequestDiff

from .review_telemetry import ReviewTelemetry


class ReviewPublication:
    """Publish a review and record its immutable platform metadata."""

    def __init__(self, publisher: ReviewPublisherPort, logger: LoggerPort) -> None:
        self._publisher = publisher
        self._logger = logger
        self._telemetry = ReviewTelemetry(logger)

    def publish_and_record(
        self,
        command: ReviewPullRequestCommand,
        review: CodeReview,
        diff: PullRequestDiff,
        pr: PullRequest,
    ) -> PullRequest:
        """Publish review evidence and return the updated aggregate."""
        started_at = time.perf_counter()
        outcome = "completed"
        self._logger.info("Publishing review to platform...")
        try:
            self._publisher.publish(command.pr_id, review, diff)
            if command.review_request_event_id is not None:
                pr = pr.record_review_request_event(command.review_request_event_id)
            if command.latest_review_id is not None:
                pr = pr.record_platform_review(
                    command.latest_review_id, command.latest_review_dismissed
                )
            return pr.add_review(review, command.head_sha)
        except Exception as exc:
            outcome = type(exc).__name__
            raise
        finally:
            self._telemetry.record_publication_attempt(
                review_session=self._review_session(command),
                pr_identifier=str(command.pr_id),
                duration_seconds=time.perf_counter() - started_at,
                outcome=outcome,
                item_count=len(review.items),
                verdict=review.verdict.value,
            )

    def _review_session(self, command: ReviewPullRequestCommand) -> str:
        """Return the persisted session identity when a daemon resumes."""
        if command.review_session:
            return command.review_session
        control = command.execution_control
        checkpoint = control.checkpoint if control is not None else None
        if checkpoint is not None:
            return checkpoint.review_session
        return control.review_start_time if control is not None else ""
