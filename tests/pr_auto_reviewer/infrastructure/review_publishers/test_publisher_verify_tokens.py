"""Tests for GithubReviewPublisher._verify_tokens preflight flow."""

from __future__ import annotations

import pytest

from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.exceptions.preflight_verification_error import (
    PreflightVerificationError,
)
from pr_auto_reviewer.domain.exceptions.review_publish_error import (
    ReviewPublishError,
)
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.issue_category import IssueCategory
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId
from pr_auto_reviewer.domain.value_objects.review_finding_status import (
    ReviewFindingStatus,
)
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict
from pr_auto_reviewer.infrastructure.github.github_review_publisher import (
    GithubReviewPublisher,
)
from tests.fakes import SpyClient
from tests.fakes.fake_review_body_renderer_factory import FakeReviewBodyRendererFactory
from tests.fixtures.integration_fixtures import FixtureHttpClient

_BODY = FakeReviewBodyRendererFactory.make()


def _build_review(verdict: ReviewVerdict = ReviewVerdict.APPROVED) -> CodeReview:
    return CodeReview(
        verdict=verdict,
        reason="LGTM",
        summary="All good",
        items=[
            ReviewFinding(id="id-1",
                severity=ItemSeverity.MINOR,
                category=IssueCategory.STYLE,
                file_path="src/foo.py",
                description="Minor style issue",
            ),
        ],
        model_used="test-model",
    )


def _preflight_error() -> PreflightVerificationError:
    return PreflightVerificationError(
        platform="forgejo",
        org="test-org",
        role="reviewer",
        http_status=403,
        step="write_access",
        url="https://codeberg.org/api/v1/repos/test-org/repo/pulls/1/requested_reviewers",
        method="POST",
    )


class TestPublisherVerifyTokens:
    def test_verify_tokens_called_during_publish(
        self, integration_data: dict,
    ) -> None:
        reviewer_spy = SpyClient(
            FixtureHttpClient(integration_data["private"], "private"),
        )
        manager_spy = SpyClient(
            FixtureHttpClient(integration_data["private"], "private"),
        )
        adapter = GithubReviewPublisher(
            body_renderer=_BODY,
            client=reviewer_spy,
            manager_client=manager_spy,
            reviewer_username="reviewer",
        )

        pr_id = PullRequestId(repository="my-org/my-repo", number=1)
        review = _build_review(ReviewVerdict.APPROVED)

        adapter.publish(pr_id, review)

        assert len(reviewer_spy.verify_calls) == 1
        assert reviewer_spy.verify_calls[0] == pr_id
        assert len(manager_spy.verify_calls) == 1
        assert manager_spy.verify_calls[0] == pr_id
        assert any(
            "requested_reviewers" in path for path, _ in manager_spy.post_calls
        )
        assert any("/reviews" in path for path, _ in reviewer_spy.post_calls)

    def test_verify_tokens_reviewer_failure_wraps_as_review_publish_error(
        self, integration_data: dict,
    ) -> None:
        reviewer_spy = SpyClient(
            FixtureHttpClient(integration_data["private"], "private"),
            fail_verify=_preflight_error(),
        )
        manager_spy = SpyClient(
            FixtureHttpClient(integration_data["private"], "private"),
        )
        adapter = GithubReviewPublisher(
            body_renderer=_BODY,
            client=reviewer_spy,
            manager_client=manager_spy,
        )
        pr_id = PullRequestId(repository="my-org/my-repo", number=42)
        review = _build_review()

        with pytest.raises(ReviewPublishError, match="my-org/my-repo#42"):
            adapter.publish(pr_id, review)

        assert len(reviewer_spy.verify_calls) == 1
        assert len(manager_spy.verify_calls) == 0

    def test_verify_tokens_owner_failure_wraps_as_review_publish_error(
        self, integration_data: dict,
    ) -> None:
        reviewer_spy = SpyClient(
            FixtureHttpClient(integration_data["private"], "private"),
        )
        manager_spy = SpyClient(
            FixtureHttpClient(integration_data["private"], "private"),
            fail_verify=_preflight_error(),
        )
        adapter = GithubReviewPublisher(
            body_renderer=_BODY,
            client=reviewer_spy,
            manager_client=manager_spy,
        )
        pr_id = PullRequestId(repository="my-org/my-repo", number=7)
        review = _build_review()

        with pytest.raises(ReviewPublishError, match="my-org/my-repo#7"):
            adapter.publish(pr_id, review)

        assert len(reviewer_spy.verify_calls) == 1
        assert len(manager_spy.verify_calls) == 1

    def test_verify_tokens_non_fatal_other_exceptions_propagate(
        self, integration_data: dict,
    ) -> None:
        """A non-PreflightVerificationError is NOT caught by _verify_tokens."""
        reviewer_spy = SpyClient(
            FixtureHttpClient(integration_data["private"], "private"),
            fail_verify=ValueError("msg"),
        )
        manager_spy = SpyClient(
            FixtureHttpClient(integration_data["private"], "private"),
        )
        adapter = GithubReviewPublisher(
            body_renderer=_BODY,
            client=reviewer_spy,
            manager_client=manager_spy,
        )

        pr_id = PullRequestId(repository="my-org/my-repo", number=1)
        review = _build_review()

        with pytest.raises(ValueError, match="msg"):
            adapter.publish(pr_id, review)

    def test_request_missing_reviewer_uses_manager_and_verdict_uses_reviewer(
        self, integration_data: dict,
    ) -> None:
        from pr_auto_reviewer.infrastructure.review_publishers.review_publishing_service import (
            ReviewPublishingService,
        )

        manager_spy = SpyClient(
            FixtureHttpClient(integration_data["private"], "private"),
        )
        reviewer_spy = SpyClient(
            FixtureHttpClient(integration_data["private"], "private"),
        )
        service = ReviewPublishingService(
            client=reviewer_spy,
            manager_client=manager_spy,
            reviewer_username="reviewer",
        )

        pr_id = PullRequestId(repository="owner/repo", number=1)
        review = _build_review()

        service.request_reviewer(pr_id)
        service.publish_formal_review(
            pr_id,
            verdict_event="APPROVE",
            body="LGTM",
            blocking=review.items,
            official=False,
        )

        manager_posts = [path for path, _ in manager_spy.post_calls]
        reviewer_posts = [path for path, _ in reviewer_spy.post_calls]
        assert "/repos/owner/repo/pulls/1/requested_reviewers" in manager_posts
        assert "/repos/owner/repo/pulls/1/reviews" in reviewer_posts
        assert not any("requested_reviewers" in path for path in reviewer_posts)

    def test_request_reviewer_skips_existing_reviewer(
        self, integration_data: dict,
    ) -> None:
        from copy import deepcopy

        from pr_auto_reviewer.infrastructure.review_publishers.review_publishing_service import (
            ReviewPublishingService,
        )

        fixture_data = deepcopy(integration_data["private"])
        fixture_data["http"]["get_pull"]["requested_reviewers"] = [
            {"login": "reviewer"},
        ]
        manager_spy = SpyClient(FixtureHttpClient(fixture_data, "private"))
        reviewer_spy = SpyClient(
            FixtureHttpClient(integration_data["private"], "private"),
        )
        service = ReviewPublishingService(
            client=reviewer_spy,
            manager_client=manager_spy,
            reviewer_username="reviewer",
        )

        service.request_reviewer(PullRequestId(repository="owner/repo", number=1))

        assert not any("requested_reviewers" in path for path, _ in manager_spy.post_calls)

    def test_publish_formal_review_with_diff_avoids_owner_api_calls(
        self, integration_data: dict,
    ) -> None:
        """When diff is provided, publish_formal_review MUST NOT call get/get_raw on manager_client."""
        from pr_auto_reviewer.domain.value_objects.commit_sha import CommitSha
        from pr_auto_reviewer.domain.value_objects.pull_request_diff import (
            PullRequestDiff,
        )
        from pr_auto_reviewer.infrastructure.review_publishers.review_publishing_service import (
            ReviewPublishingService,
        )

        manager_spy = SpyClient(
            FixtureHttpClient(integration_data["private"], "private"),
        )
        reviewer_spy = SpyClient(
            FixtureHttpClient(integration_data["private"], "private"),
        )
        service = ReviewPublishingService(client=reviewer_spy, manager_client=manager_spy)

        pr_id = PullRequestId(repository="owner/repo", number=1)
        diff = PullRequestDiff(
            pr_id=pr_id,
            head_sha=CommitSha("abc123def456"),
            diff_content="diff --git a/file.py b/file.py\n+print('hello')",
        )

        service.publish_formal_review(
            pr_id,
            verdict_event="APPROVE",
            body="LGTM",
            blocking=[],
            official=False,
            diff=diff,
        )

        assert len(manager_spy.get_calls) == 0, (
            f"Expected 0 get() calls on manager_client when diff is provided, got {manager_spy.get_calls}"
        )
        assert len(manager_spy.get_raw_calls) == 0, (
            f"Expected 0 get_raw() calls on manager_client when diff is provided, got {manager_spy.get_raw_calls}"
        )

    def test_inline_comments_exclude_terminal_records(
        self, integration_data: dict,
    ) -> None:
        from pr_auto_reviewer.infrastructure.review_publishers.review_publishing_service import (
            ReviewPublishingService,
        )

        client = SpyClient(
            FixtureHttpClient(integration_data["private"], "private"),
        )
        service = ReviewPublishingService(client=client, manager_client=client)
        terminal = ReviewFinding(
            id="terminal",
            severity=ItemSeverity.MAJOR,
            category=IssueCategory.BUG,
            file_path="file.py",
            description="Already resolved",
            current_code="print('hello')",
            status=ReviewFindingStatus.RESOLVED,
        )
        active = ReviewFinding(
            id="active",
            severity=ItemSeverity.MAJOR,
            category=IssueCategory.BUG,
            file_path="file.py",
            description="Still active",
            current_code="print('hello')",
            status=ReviewFindingStatus.OPEN,
        )
        terminal_suggestion = ReviewFinding(
            id="terminal-suggestion",
            severity=ItemSeverity.INFO,
            category=IssueCategory.STYLE,
            file_path="file.py",
            description="Already suggested",
            current_code="print('hello')",
            status=ReviewFindingStatus.DISMISSED,
        )
        diff = "diff --git a/file.py b/file.py\n@@ -1 +1 @@\n+print('hello')\n"

        comments = service.build_inline_comments(
            diff, [terminal, active], [terminal_suggestion],
        )

        assert len(comments) == 1
        assert comments[0]["body"] == "Still active"
