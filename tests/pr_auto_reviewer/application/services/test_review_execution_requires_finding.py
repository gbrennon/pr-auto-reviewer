from types import SimpleNamespace
from typing import cast

import pytest

from pr_auto_reviewer.application.services.prepared_review import PreparedReview
from pr_auto_reviewer.application.services.review_execution import ReviewExecution
from pr_auto_reviewer.application.services.review_preparation import ReviewPreparation
from pr_auto_reviewer.application.services.review_publication import ReviewPublication
from pr_auto_reviewer.application.services.review_pull_request_service import (
    ReviewPullRequestDependencies,
)
from pr_auto_reviewer.application.services.review_result_enricher import (
    ReviewResultEnricher,
)
from pr_auto_reviewer.application.services.review_runner import ReviewRunner
from pr_auto_reviewer.domain.entities.pull_request import PullRequest
from pr_auto_reviewer.domain.exceptions.review_budget_exhausted_error import (
    ReviewBudgetExhaustedError,
)
from pr_auto_reviewer.domain.exceptions.review_verdict_error import ReviewVerdictError
from pr_auto_reviewer.domain.fragments.entities.composed_prompt import ComposedPrompt
from pr_auto_reviewer.domain.messages.commands.review_pull_request_command import (
    ReviewPullRequestCommand,
)
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.commit_sha import CommitSha
from pr_auto_reviewer.domain.value_objects.pull_request_diff import PullRequestDiff
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict


class TestReviewExecutionRequiresFinding:
    """Verify clean approved reviews are publishable."""

    def test_publishes_approved_review_without_findings(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        pr_id = PullRequestId(repository="owner/repo", number=7)
        sha = CommitSha(value="a" * 40)
        pull_request = PullRequest(id=pr_id, title="Title", head_sha=sha)
        review = CodeReview(
            verdict=ReviewVerdict.APPROVED,
            reason="No issues",
            summary="Review complete",
            items=[],
            model_used="model",
        )
        prepared = PreparedReview(
            pull_request=pull_request,
            eligible=True,
            started_at=0.0,
            diff=PullRequestDiff(pr_id=pr_id, head_sha=sha, diff_content="diff"),
            composed=ComposedPrompt(content="prompt", fragments_used=[], total_tokens=0),
        )
        saved: list[PullRequest] = []
        dependencies = SimpleNamespace(
            pr_repository=SimpleNamespace(
                find=lambda _: pull_request,
                save=saved.append,
            ),
            logger=SimpleNamespace(debug=lambda _: None),
            review_publisher=SimpleNamespace(),
            command_bus=SimpleNamespace(dispatch=lambda *_: None),
        )
        execution = ReviewExecution(cast(ReviewPullRequestDependencies, dependencies))
        execution._preparation = cast(
            ReviewPreparation, SimpleNamespace(prepare=lambda *_: prepared),
        )
        execution._runner = cast(ReviewRunner, SimpleNamespace(run=lambda *_: review))
        execution._enricher = cast(ReviewResultEnricher, SimpleNamespace(enrich=lambda *_: review))
        execution._publication = cast(
            ReviewPublication,
            SimpleNamespace(
                publish_and_record=lambda command, result, diff, pr: pr.add_review(
                    result, command.head_sha
                ),
            ),
        )
        monkeypatch.setattr(
            "pr_auto_reviewer.application.services.review_execution.ReviewStateCoordinator",
            lambda *args: SimpleNamespace(apply=lambda pr, result, *_: (pr, result)),
        )
        command = ReviewPullRequestCommand(pr_id=pr_id, head_sha=sha, title="Title")

        result = execution.run(command)

        assert result.reviewed is True
        assert saved[-1].reviews == (review,)

    def test_budget_exhaustion_fails_closed_without_publish_or_save(self) -> None:
        pr_id = PullRequestId(repository="owner/repo", number=8)
        sha = CommitSha(value="b" * 40)
        pull_request = PullRequest(id=pr_id, title="Title", head_sha=sha)
        prepared = PreparedReview(
            pull_request=pull_request,
            eligible=True,
            started_at=0.0,
            diff=PullRequestDiff(pr_id=pr_id, head_sha=sha, diff_content="diff"),
            composed=ComposedPrompt(
                content="prompt", fragments_used=[], total_tokens=0
            ),
        )
        saved: list[PullRequest] = []
        dependencies = SimpleNamespace(
            pr_repository=SimpleNamespace(
                find=lambda _: pull_request,
                save=saved.append,
            ),
            logger=SimpleNamespace(debug=lambda _: None),
            review_publisher=SimpleNamespace(),
            command_bus=SimpleNamespace(dispatch=lambda *_: None),
        )
        execution = ReviewExecution(cast(ReviewPullRequestDependencies, dependencies))
        execution._preparation = cast(
            ReviewPreparation, SimpleNamespace(prepare=lambda *_: prepared),
        )
        execution._runner = cast(
            ReviewRunner,
            SimpleNamespace(
                run=lambda *_args: (_ for _ in ()).throw(
                    ReviewBudgetExhaustedError("phase budget exhausted")
                )
            ),
        )
        published: list[tuple[object, ...]] = []
        execution._publication = cast(
            ReviewPublication,
            SimpleNamespace(
                publish_and_record=lambda *args: published.append(args)
            ),
        )
        command = ReviewPullRequestCommand(pr_id=pr_id, head_sha=sha, title="Title")

        with pytest.raises(ReviewVerdictError) as error:
            execution.run(command)

        assert error.value.duration_seconds is not None
        assert published == []
        assert saved == []
