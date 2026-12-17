import pytest

from pr_auto_reviewer.domain.entities.pull_request import PullRequest
from pr_auto_reviewer.domain.messages.commands.review_pull_request_command import (
    ReviewPullRequestCommand,
)
from pr_auto_reviewer.domain.services.review_eligibility import ReviewEligibility
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.commit_sha import CommitSha
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId
from pr_auto_reviewer.domain.value_objects.review_checkpoint import ReviewCheckpoint
from pr_auto_reviewer.domain.value_objects.review_execution_control import (
    ReviewExecutionControl,
)
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict


def _pr(*, reviewed: bool = True, event_id: int | None = None) -> PullRequest:
    sha = CommitSha("abc123")
    reviews = (
        (
            CodeReview(
                verdict=ReviewVerdict.APPROVED,
                reason="Reviewed.",
                summary="Summary.",
                items=[],
                model_used="test-model",
            ),
        )
        if reviewed
        else ()
    )
    return PullRequest(
        id=PullRequestId("forgejo:owner/repo", 1),
        title="Test",
        head_sha=sha,
        reviews=reviews,
        last_review_request_event_id=event_id,
    )


def _checkpoint(
    *,
    repository: str = "forgejo:owner/repo",
    pr_number: int = 1,
    head_sha: str = "abc123",
) -> ReviewCheckpoint:
    return ReviewCheckpoint(
        schema_version=1,
        repository=repository,
        pr_number=pr_number,
        head_sha=head_sha,
        review_session="session-1",
        review_start_time="2026-12-16T00:00:00+00:00",
        active_elapsed_seconds=20.5,
        current_attempt=1,
        feedback_round=0,
        phase_name="bug_hunt",
        phase_index=0,
        completed_turn=2,
        conversation_messages=(),
        guardrail_counters=(),
        seen_tool_keys=(),
        replayed_tool_keys=(),
        accumulated_praise=(),
        accumulated_suggestions=(),
        current_turn_state=None,
        completed_phase_results=(),
        completed_findings=(),
        next_phase_brief=None,
        next_resume_cycle=5,
    )


def _command(
    *,
    force: bool = False,
    review_request_event_id: int | None = None,
    execution_control: ReviewExecutionControl | None = None,
) -> ReviewPullRequestCommand:
    return ReviewPullRequestCommand(
        pr_id=PullRequestId("forgejo:owner/repo", 1),
        head_sha=CommitSha("abc123"),
        title="Test",
        force=force,
        review_request_event_id=review_request_event_id,
        execution_control=execution_control,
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

    def test_matching_checkpoint_resumes_reviewed_same_sha(self) -> None:
        checkpoint = _checkpoint()
        control = ReviewExecutionControl(
            repository=checkpoint.repository,
            pr_number=checkpoint.pr_number,
            head_sha=checkpoint.head_sha,
            review_start_time=checkpoint.review_start_time,
            poll_interval_seconds=10,
            threshold_seconds=20,
            current_cycle=4,
            checkpoint=checkpoint,
        )

        assert ReviewEligibility().check(
            _command(execution_control=control),
            _pr(),
        )

    @pytest.mark.parametrize(
        ("repository", "pr_number", "head_sha"),
        [
            ("forgejo:other/repo", 1, "abc123"),
            ("forgejo:owner/repo", 2, "abc123"),
            ("forgejo:owner/repo", 1, "different"),
        ],
    )
    def test_mismatched_checkpoint_does_not_bypass_same_sha(
        self,
        repository: str,
        pr_number: int,
        head_sha: str,
    ) -> None:
        checkpoint = _checkpoint(
            repository=repository,
            pr_number=pr_number,
            head_sha=head_sha,
        )
        control = ReviewExecutionControl(
            repository=checkpoint.repository,
            pr_number=checkpoint.pr_number,
            head_sha=checkpoint.head_sha,
            review_start_time=checkpoint.review_start_time,
            poll_interval_seconds=10,
            threshold_seconds=20,
            current_cycle=4,
            checkpoint=checkpoint,
        )

        assert not ReviewEligibility().check(
            _command(execution_control=control),
            _pr(),
        )
