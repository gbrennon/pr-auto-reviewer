from pr_auto_reviewer.domain.entities.pull_request import PullRequest
from pr_auto_reviewer.domain.messages.commands.review_pull_request_command import (
    ReviewPullRequestCommand,
)
from pr_auto_reviewer.domain.services.review_eligibility import ReviewEligibility
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.commit_sha import CommitSha
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId
from pr_auto_reviewer.domain.value_objects.review_execution_control import (
    ReviewExecutionControl,
)
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict


def _pr(*, reviewed: bool = True, event_id: int | None = None) -> PullRequest:
    sha = CommitSha("abc123")
    reviews = (
        CodeReview(
            verdict=ReviewVerdict.APPROVED,
            reason="Reviewed.",
            summary="Summary.",
            items=[],
            model_used="test-model",
        ),
    ) if reviewed else ()
    return PullRequest(
        id=PullRequestId("forgejo:owner/repo", 1),
        title="Test",
        head_sha=sha,
        reviews=reviews,
        last_review_request_event_id=event_id,
    )

def _command(
    *,
    force: bool = False,
    review_request_event_id: int | None = None,
) -> ReviewPullRequestCommand:
    return ReviewPullRequestCommand(
        pr_id=PullRequestId("forgejo:owner/repo", 1),
        head_sha=CommitSha("abc123"),
        title="Test",
        force=force,
        review_request_event_id=review_request_event_id,
    )

class TestReviewEligibility:
    def test_force_always_reviews(self) -> None:
        assert ReviewEligibility().check(_command(force=True), _pr())

    def test_new_review_request_event_reviews_same_sha(self) -> None:
        assert ReviewEligibility().check(
            _command(review_request_event_id=5), _pr(event_id=4)
        )

    def test_reviewed_same_sha_without_override_is_skipped(self) -> None:
        assert not ReviewEligibility().check(_command(), _pr())

    def test_matching_checkpoint_resumes_same_sha_without_force(self) -> None:
        control = ReviewExecutionControl(
            checkpoint_id="checkpoint-1",
            repository="forgejo:owner/repo",
            pr_number=1,
            head_sha="abc123",
            review_session="session-1",
            review_start_time=1.0,
            active_elapsed_seconds=2.0,
            segment_start_time=3.0,
            threshold_seconds=600,
            next_resume_cycle=2,
            resumed=True,
        )
        command = ReviewPullRequestCommand(
            pr_id=PullRequestId("forgejo:owner/repo", 1),
            head_sha=CommitSha("abc123"),
            title="Test",
            execution_control=control,
        )
        assert ReviewEligibility().check(command, _pr()) is True
