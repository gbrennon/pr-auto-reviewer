from __future__ import annotations

import pytest

from pr_auto_reviewer.application.services.review_publication import ReviewPublication
from pr_auto_reviewer.domain.entities.pull_request import PullRequest
from pr_auto_reviewer.domain.messages.commands.review_pull_request_command import (
    ReviewPullRequestCommand,
)
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.commit_sha import CommitSha
from pr_auto_reviewer.domain.value_objects.pull_request_diff import PullRequestDiff
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict
from tests.pr_auto_reviewer.application.services.fake_logger import FakeLoggerPort


class _Publisher:
    def publish(self, *_args: object) -> None:
        return None


class _FailingPublisher:
    def publish(self, *_args: object) -> None:
        raise ValueError("publication failed")


class _LoggerFailsAfterFirstInfo(FakeLoggerPort):
    def info(self, message: str) -> None:
        if self.calls:
            raise RuntimeError("logger unavailable")
        super().info(message)


class TestReviewPublicationTelemetry:
    @staticmethod
    def _review() -> CodeReview:
        return CodeReview(
            verdict=ReviewVerdict.APPROVED,
            reason="clean",
            summary="No issues",
            items=[],
            model_used="test-model",
        )

    @staticmethod
    def _inputs() -> tuple[PullRequest, PullRequestDiff]:
        pr_id = PullRequestId(repository="owner/repo", number=42)
        sha = CommitSha(value="abc123")
        pr = PullRequest(id=pr_id, title="Review", head_sha=sha)
        diff = PullRequestDiff(
            pr_id=pr_id,
            head_sha=sha,
            diff_content="diff --git a/src/example.py b/src/example.py\n",
        )
        return pr, diff

    def test_publication_uses_flow_session_for_fresh_review(self) -> None:
        logger = FakeLoggerPort()
        publication = ReviewPublication(_Publisher(), logger)
        pr, diff = self._inputs()
        command = ReviewPullRequestCommand(
            pr_id=pr.id,
            head_sha=pr.head_sha,
            title=pr.title,
            review_session="fresh-session",
        )

        publication.publish_and_record(command, self._review(), diff, pr)

        assert "event=publication_attempt" in logger.calls[-1][1]
        assert "review_session=fresh-session" in logger.calls[-1][1]

    def test_publication_uses_checkpoint_session_for_resumed_review(self) -> None:
        logger = FakeLoggerPort()
        publication = ReviewPublication(_Publisher(), logger)
        pr, diff = self._inputs()
        command = ReviewPullRequestCommand(
            pr_id=pr.id,
            head_sha=pr.head_sha,
            title=pr.title,
            review_session="saved-session",
        )

        publication.publish_and_record(command, self._review(), diff, pr)

        assert "review_session=saved-session" in logger.calls[-1][1]
    def test_logger_failure_does_not_mask_publication_exception(self) -> None:
        logger = _LoggerFailsAfterFirstInfo()
        publication = ReviewPublication(_FailingPublisher(), logger)
        pr, diff = self._inputs()
        command = ReviewPullRequestCommand(
            pr_id=pr.id,
            head_sha=pr.head_sha,
            title=pr.title,
            review_session="session",
        )

        with pytest.raises(ValueError, match="publication failed"):
            publication.publish_and_record(command, self._review(), diff, pr)
