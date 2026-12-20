import logging

from pr_auto_reviewer.application.ports.outbound.review_publisher_port import (
    ReviewPublisherPort,
)
from pr_auto_reviewer.domain.exceptions.review_publish_error import ReviewPublishError
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.pull_request_diff import (
    PullRequestDiff,
)
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId
from pr_auto_reviewer.infrastructure.client.git_platform_http_client import (
    GitPlatformHttpClient,
)
from pr_auto_reviewer.infrastructure.review_publishers._review_processor import (
    ReviewPublisherProcessor,
)
from pr_auto_reviewer.infrastructure.review_publishers.forgejo_verdict_event_mapper import (
    ForgejoVerdictEventMapper,
)
from pr_auto_reviewer.infrastructure.review_publishers.review_body_renderer import (
    ReviewBodyRenderer,
)
from pr_auto_reviewer.infrastructure.review_publishers.review_publishing_service import (
    ReviewPublishingService,
)

logger = logging.getLogger(__name__)


class ForgejoReviewPublisher(ReviewPublisherPort):
    """Publishes a ``CodeReview`` as a Forgejo/Codeberg PR review."""

    def __init__(
        self,
        body_renderer: ReviewBodyRenderer,
        client: GitPlatformHttpClient,
        manager_client: GitPlatformHttpClient,
        reviewer_username: str = "",
    ) -> None:
        self._publishing = ReviewPublishingService(
            client, manager_client, reviewer_username,
        )
        self._processor = ReviewPublisherProcessor(
            body_renderer,
            ForgejoVerdictEventMapper(),
        )

    def publish(self, pr_id: PullRequestId, review: CodeReview, diff: PullRequestDiff | None = None) -> None:
        self._publishing.verify_tokens(pr_id)
        self._publishing.request_reviewer(pr_id)

        processed = self._processor.process(
            pr_id,
            review,
            include_non_blocking_in_formal_body=True,
        )

        logger.info(
            "Publishing review for PR %s: verdict=%s, event=%s, "
            "items_count=%d, summary_len=%d",
            pr_id,
            review.verdict.value,
            processed.verdict_event,
            len(review.items),
            len(review.summary) if review.summary else 0,
        )

        if processed.is_comment_only:
            self._publishing.publish_comment(pr_id, processed.body)
            return

        try:
            self._publishing.publish_formal_review(
                pr_id,
                processed.verdict_event,
                processed.body,
                processed.blocking_items,
                platform="forgejo",
                official=True,
                diff_headers=None,
                diff=diff,
            )
        except ReviewPublishError as exc:
            cause = exc.__cause__
            response = getattr(cause, "response", None)
            response_text = getattr(response, "text", "")
            rejection_text = f"{exc} {response_text}".lower()
            if (
                review.verdict.value
                not in {"approved", "changes_requested"}
                or "own pull is not allowed" not in rejection_text
            ):
                raise
            logger.warning(
                "Forgejo rejected self-%s for %s; posting the rendered "
                "review as a comment",
                review.verdict.value,
                pr_id,
            )
            self._publishing.publish_comment_strict(pr_id, processed.body)

