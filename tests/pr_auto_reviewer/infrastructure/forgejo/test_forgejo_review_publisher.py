"""Tests for ForgejoReviewPublisher publish comment/formal routing."""

from types import SimpleNamespace

import pytest
import requests

from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.exceptions.review_publish_error import ReviewPublishError
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict
from pr_auto_reviewer.infrastructure.forgejo.forgejo_review_publisher import (
    ForgejoReviewPublisher,
)
from tests.fakes import SpyClient
from tests.fakes.fake_review_body_renderer_factory import FakeReviewBodyRendererFactory
from tests.fixtures.integration_fixtures import FixtureHttpClient

_BODY = FakeReviewBodyRendererFactory.make()


def _review(verdict: ReviewVerdict) -> CodeReview:
    return CodeReview(
        verdict=verdict,
        reason="ok",
        summary="ok",
        items=[],
        model_used="m",
    )


class TestForgejoReviewPublisher:
    """Behaviour of ForgejoReviewPublisher.publish for non-COMMENT verdicts."""

    def test_publish_approved_review_posts_formal_review(
        self, integration_data: dict,
    ) -> None:
        reviewer = SpyClient(
            FixtureHttpClient(integration_data["private"], "private"),
        )
        owner = SpyClient(
            FixtureHttpClient(integration_data["private"], "private"),
        )
        adapter = ForgejoReviewPublisher(
            body_renderer=_BODY,
            client=reviewer,
            manager_client=owner,
        )
        pr_id = PullRequestId(repository="my-org/my-repo", number=7)

        adapter.publish(pr_id, _review(ReviewVerdict.APPROVED))

        assert reviewer.verify_calls == [pr_id]
        assert any("/reviews" in path for path, _ in reviewer.post_calls)

    def test_self_approval_rejection_posts_review_body_as_comment(
        self, integration_data: dict, monkeypatch,
    ) -> None:
        reviewer = SpyClient(
            FixtureHttpClient(integration_data["private"], "private"),
        )
        owner = SpyClient(
            FixtureHttpClient(integration_data["private"], "private"),
        )
        comment_payloads: list[dict] = []

        def reject_approval(path, body, *, repo=None):
            if "/reviews" in path:
                raise requests.HTTPError(
                    "422 Client Error",
                    response=SimpleNamespace(
                        text="approve your own pull is not allowed",
                    ),
                )
            comment_payloads.append(body)
            return {"id": 99}

        monkeypatch.setattr(reviewer, "post", reject_approval)
        adapter = ForgejoReviewPublisher(
            body_renderer=_BODY,
            client=reviewer,
            manager_client=owner,
        )

        adapter.publish(
            PullRequestId(repository="my-org/my-repo", number=7),
            _review(ReviewVerdict.APPROVED),
        )

    def test_self_rejection_posts_review_body_as_comment(
        self, integration_data: dict, monkeypatch,
    ) -> None:
        reviewer = SpyClient(
            FixtureHttpClient(integration_data["private"], "private"),
        )
        owner = SpyClient(
            FixtureHttpClient(integration_data["private"], "private"),
        )
        comment_payloads: list[dict] = []

        def reject_review(path, body, *, repo=None):
            if "/reviews" in path:
                raise requests.HTTPError(
                    "422 Client Error",
                    response=SimpleNamespace(
                        text="reject your own pull is not allowed",
                    ),
                )
            comment_payloads.append(body)
            return {"id": 99}

        monkeypatch.setattr(reviewer, "post", reject_review)
        adapter = ForgejoReviewPublisher(
            body_renderer=_BODY,
            client=reviewer,
            manager_client=owner,
        )

        adapter.publish(
            PullRequestId(repository="my-org/my-repo", number=7),
            _review(ReviewVerdict.CHANGES_REQUESTED),
        )

        assert len(comment_payloads) == 1
        assert "ok" in comment_payloads[0]["body"]

        assert len(comment_payloads) == 1
        assert "ok" in comment_payloads[0]["body"]

    def test_self_approval_comment_failure_is_not_suppressed(
        self, integration_data: dict, monkeypatch,
    ) -> None:
        reviewer = SpyClient(
            FixtureHttpClient(integration_data["private"], "private"),
        )
        owner = SpyClient(
            FixtureHttpClient(integration_data["private"], "private"),
        )

        def reject_everything(path, body, *, repo=None):
            raise requests.RequestException("comment endpoint unavailable")

        monkeypatch.setattr(reviewer, "post", reject_everything)
        adapter = ForgejoReviewPublisher(
            body_renderer=_BODY,
            client=reviewer,
            manager_client=owner,
        )

        with pytest.raises(ReviewPublishError, match="comment"):
            adapter.publish(
                PullRequestId(repository="my-org/my-repo", number=7),
                _review(ReviewVerdict.APPROVED),
            )

    def test_publish_mixed_review_posts_one_formal_review(
        self, integration_data: dict, monkeypatch,
    ) -> None:
        post_payloads = []

        def record_post(path, body, *, repo=None):
            post_payloads.append((path, body))
            return {"id": 1}

        reviewer = SpyClient(
            FixtureHttpClient(integration_data["private"], "private"),
        )
        monkeypatch.setattr(reviewer, "post", record_post)
        owner = SpyClient(
            FixtureHttpClient(integration_data["private"], "private"),
        )
        adapter = ForgejoReviewPublisher(
            body_renderer=_BODY,
            client=reviewer,
            manager_client=owner,
        )
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="Needs changes",
            summary="Mixed findings",
            items=[
                ReviewFinding(
                    id="b1",
                    severity=ItemSeverity.MAJOR,
                    category="bug",
                    file_path="src/main.py",
                    description="Blocking finding",
                ),
                ReviewFinding(
                    id="n1",
                    severity=ItemSeverity.MINOR,
                    category="style",
                    file_path="src/main.py",
                    description="Non-blocking finding",
                ),
            ],
            suggestions=[
                ReviewFinding(
                    id="s1",
                    severity=ItemSeverity.INFO,
                    category="style",
                    file_path="src/main.py",
                    description="Active suggestion",
                ),
            ],
            model_used="m",
        )

        adapter.publish(
            PullRequestId(repository="my-org/my-repo", number=7),
            review,
        )

        review_payloads = [
            body for path, body in post_payloads if "/reviews" in path
        ]
        comment_payloads = [
            body for path, body in post_payloads if "/comments" in path
        ]
        assert len(review_payloads) == 1
        assert comment_payloads == []
        assert "Blocking finding" in review_payloads[0]["body"]
        assert "Non-blocking finding" in review_payloads[0]["body"]
        assert "Active suggestion" in review_payloads[0]["body"]

