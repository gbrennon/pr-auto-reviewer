from dataclasses import replace
from pathlib import Path

from pr_auto_reviewer.application.dtos.responses.review_pull_request_response import (
    ReviewPullRequestResponse,
)
from pr_auto_reviewer.application.services.prepared_review import (
    PreparedReview,
)
from pr_auto_reviewer.application.services.review_runner import (
    ReviewRunner,
)
from pr_auto_reviewer.domain.exceptions.review_budget_exhausted_error import (
    ReviewBudgetExhaustedError,
)
from pr_auto_reviewer.domain.exceptions.review_verdict_error import ReviewVerdictError
from pr_auto_reviewer.domain.services.review_eligibility import ReviewEligibility
from pr_auto_reviewer.domain.services.review_history_policy import ReviewHistoryPolicy
from pr_auto_reviewer.domain.value_objects.review_audit_result import ReviewAuditResult
from pr_auto_reviewer.domain.value_objects.review_finding_status import (
    ReviewFindingStatus,
)
from pr_auto_reviewer.domain.value_objects.review_plan import ReviewPlan
from tests.fakes.fake_logger import FakeLogger
from tests.pr_auto_reviewer.application.services.fake_logger import FakeLoggerPort

from ._helpers import *


class TestReviewPullRequestService:
    def test_new_pr_full_flow(
        self, mock_pr_repository, mock_changeset_fetcher,
        mock_review_context_factory, mock_llm_review, mock_review_publisher,
    ):
        cmd = _cmd()
        diff = _diff_fixture(cmd.pr_id, cmd.head_sha)
        mock_pr_repository.find.return_value = None
        mock_changeset_fetcher.fetch.return_value = diff
        mock_llm_review.review_prompt.return_value = _review(
            ReviewVerdict.APPROVED,
            items=[ReviewFinding(
                id="finding-1",
                severity=ItemSeverity.MINOR,
                category=IssueCategory.QUALITY,
                file_path="src/main.py",
                description="Grounded test finding",
            )],
        )

        ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository,
            mock_changeset_fetcher,
            mock_review_context_factory,
            mock_llm_review,
            mock_review_publisher,
            logger=FakeLogger(),
        )).execute(_request(cmd))

        mock_pr_repository.find.assert_called_once_with(cmd.pr_id)
        mock_changeset_fetcher.fetch.assert_called_once_with(
            cmd.pr_id, cmd.head_sha
        )
        mock_review_context_factory.build.assert_called_once()
        mock_llm_review.review_prompt.assert_called_once()
        mock_review_publisher.publish.assert_called_once()
        args, _ = mock_review_publisher.publish.call_args
        assert args[2] is not None, "diff should be passed to publisher"
        mock_pr_repository.save.assert_called_once()
        assert mock_pr_repository.save.call_args.args[0].head_sha == cmd.head_sha

    def test_already_reviewed_sha_skips_review(
        self, mock_pr_repository, mock_changeset_fetcher,
        mock_review_context_factory, mock_llm_review, mock_review_publisher,
    ):
        cmd = _cmd()
        existing = _pr(cmd.pr_id, cmd.head_sha)
        existing = existing.add_review(_review(), cmd.head_sha)
        mock_pr_repository.find.return_value = existing

        reviewed = ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository,
            mock_changeset_fetcher,
            mock_review_context_factory,
            mock_llm_review,
            mock_review_publisher,
            logger=FakeLogger(),
        )).execute(_request(cmd))

        assert reviewed.reviewed is False
        assert reviewed.duration_seconds is None
        mock_changeset_fetcher.fetch.assert_not_called()
        mock_review_context_factory.build.assert_not_called()
        mock_llm_review.review_prompt.assert_not_called()
        mock_review_publisher.publish.assert_not_called()
        mock_pr_repository.save.assert_called_once()
    def test_already_reviewed_sha_skips_before_token_verifier_and_downstream(
        self, mock_pr_repository, mock_changeset_fetcher,
        mock_review_context_factory, mock_llm_review, mock_review_publisher,
    ):
        cmd = _cmd()
        existing = _pr(cmd.pr_id, cmd.head_sha)
        existing = existing.add_review(_review(), cmd.head_sha)
        mock_pr_repository.find.return_value = existing
        token_verifier = MagicMock()

        reviewed = ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository,
            mock_changeset_fetcher,
            mock_review_context_factory,
            mock_llm_review,
            mock_review_publisher,
            token_verifier=token_verifier,
            logger=FakeLogger(),
        )).execute(_request(cmd))

        assert reviewed.reviewed is False
        assert reviewed.duration_seconds is None
        token_verifier.can_review.assert_not_called()
        token_verifier.verify.assert_not_called()
        mock_changeset_fetcher.fetch.assert_not_called()
        mock_review_context_factory.build.assert_not_called()
        mock_llm_review.review_prompt.assert_not_called()
        mock_review_publisher.publish.assert_not_called()
        mock_pr_repository.save.assert_called_once()


    def test_inconclusive_review_is_not_persisted_for_same_sha(
        self, mock_pr_repository, mock_changeset_fetcher,
        mock_review_context_factory, mock_llm_review, mock_review_publisher,
    ):
        cmd = _cmd()
        existing = _pr(cmd.pr_id, cmd.head_sha)
        diff = replace(_diff_fixture(cmd.pr_id, cmd.head_sha), clone_path=Path("/repo"))
        command_bus = MagicMock()
        command_bus.dispatch.side_effect = [
            ReviewAuditResult(items=(), suggestions=(), lifecycles=()),
            ReviewVerdictError("inconclusive"),
        ]
        mock_pr_repository.find.return_value = existing
        mock_changeset_fetcher.fetch.return_value = diff

        service = ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository,
            mock_changeset_fetcher,
            mock_review_context_factory,
            mock_llm_review,
            mock_review_publisher,
            command_bus=command_bus,
            plan=object(),
            logger=FakeLogger(),
        ))

        with pytest.raises(ReviewVerdictError, match="inconclusive"):
            service.execute(_request(cmd))

        mock_pr_repository.save.assert_not_called()

    def test_budget_exhaustion_is_not_persisted_as_inconclusive_review(
        self, mock_pr_repository, mock_changeset_fetcher,
        mock_review_context_factory, mock_llm_review, mock_review_publisher,
    ):
        cmd = _cmd()
        existing = _pr(cmd.pr_id, cmd.head_sha)
        diff = replace(_diff_fixture(cmd.pr_id, cmd.head_sha), clone_path=Path("/repo"))
        command_bus = MagicMock()
        command_bus.dispatch.side_effect = [
            ReviewAuditResult(items=(), suggestions=(), lifecycles=()),
            ReviewBudgetExhaustedError("no progress"),
        ]
        mock_pr_repository.find.return_value = existing
        mock_changeset_fetcher.fetch.return_value = diff

        service = ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository,
            mock_changeset_fetcher,
            mock_review_context_factory,
            mock_llm_review,
            mock_review_publisher,
            command_bus=command_bus,
            plan=object(),
            logger=FakeLogger(),
        ))

        with pytest.raises(ReviewVerdictError, match="budget exhausted"):
            service.execute(_request(cmd))

        mock_pr_repository.save.assert_not_called()

    def test_publication_failure_does_not_persist_review_state(
        self,
        mock_pr_repository,
        mock_changeset_fetcher,
        mock_review_context_factory,
        mock_llm_review,
        mock_review_publisher,
    ):
        cmd = _cmd()
        diff = _diff_fixture(cmd.pr_id, cmd.head_sha)
        mock_pr_repository.find.return_value = None
        mock_changeset_fetcher.fetch.return_value = diff
        mock_llm_review.review_prompt.return_value = _review(
            ReviewVerdict.APPROVED,
            items=[ReviewFinding(
                id="publish-failure-finding",
                severity=ItemSeverity.MINOR,
                category=IssueCategory.QUALITY,
                file_path="src/main.py",
                description="Grounded publish failure finding",
            )],
        )
        mock_review_publisher.publish.side_effect = RuntimeError("publish failed")

        service = ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository,
            mock_changeset_fetcher,
            mock_review_context_factory,
            mock_llm_review,
            mock_review_publisher,
            logger=FakeLogger(),
        ))

        with pytest.raises(RuntimeError, match="publish failed"):
            service.execute(_request(cmd))

        mock_pr_repository.save.assert_not_called()

    def test_force_bypasses_idempotency_guard(
        self, mock_pr_repository, mock_changeset_fetcher,
        mock_review_context_factory, mock_llm_review, mock_review_publisher,
    ):
        sha = _sha()
        cmd = ReviewPullRequestCommand(
            pr_id=_pr_id(),
            head_sha=sha,
            title="Add feature X",
            force=True,
        )
        existing = _pr(cmd.pr_id, sha)
        existing = existing.add_review(_review(), sha)
        diff = _diff_fixture(cmd.pr_id, cmd.head_sha)
        mock_pr_repository.find.return_value = existing
        mock_changeset_fetcher.fetch.return_value = diff
        mock_llm_review.review_prompt.return_value = _review(
            ReviewVerdict.APPROVED,
            items=[ReviewFinding(
                id="forced-finding",
                severity=ItemSeverity.MINOR,
                category=IssueCategory.QUALITY,
                file_path="src/main.py",
                description="Grounded forced finding",
            )],
        )

        ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository,
            mock_changeset_fetcher,
            mock_review_context_factory,
            mock_llm_review,
            mock_review_publisher,
            logger=FakeLogger(),
        )).execute(_request(cmd))

        mock_changeset_fetcher.fetch.assert_called_once()
        mock_review_context_factory.build.assert_called_once()
        mock_llm_review.review_prompt.assert_called_once()
        mock_review_publisher.publish.assert_called_once()
        mock_pr_repository.save.assert_called_once()

    def test_stale_review_request_does_not_bypass_same_sha_guard(
        self, mock_pr_repository, mock_changeset_fetcher,
        mock_review_context_factory, mock_llm_review, mock_review_publisher,
    ):
        sha = _sha()
        cmd = ReviewPullRequestCommand(
            pr_id=_pr_id(),
            head_sha=sha,
            title="Add feature X",
            review_requested=True,
        )
        existing = PullRequest(
            id=cmd.pr_id, title=cmd.title, head_sha=sha,
        ).add_review(_review(), sha)
        mock_pr_repository.find.return_value = existing

        ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository, mock_changeset_fetcher,
            mock_review_context_factory, mock_llm_review,
            mock_review_publisher,
            logger=FakeLogger(),
        )).execute(_request(cmd))

        mock_changeset_fetcher.fetch.assert_not_called()
        mock_review_context_factory.build.assert_not_called()
        mock_llm_review.review_prompt.assert_not_called()
        mock_review_publisher.publish.assert_not_called()
        mock_pr_repository.save.assert_called_once()

    def test_new_review_request_event_bypasses_same_sha_guard(
        self, mock_pr_repository, mock_changeset_fetcher,
        mock_review_context_factory, mock_llm_review, mock_review_publisher,
    ):
        sha = _sha()
        cmd = ReviewPullRequestCommand(
            pr_id=_pr_id(),
            head_sha=sha,
            title="Add feature X",
            review_requested=True,
            review_request_event_id=2,
        )
        existing = PullRequest(
            id=cmd.pr_id,
            title=cmd.title,
            head_sha=sha,
            last_review_request_event_id=1,
        ).add_review(_review(), sha)
        mock_pr_repository.find.return_value = existing
        mock_changeset_fetcher.fetch.return_value = _diff_fixture(
            cmd.pr_id, cmd.head_sha
        )
        mock_llm_review.review_prompt.return_value = _review(
            ReviewVerdict.APPROVED,
            items=[ReviewFinding(
                id="request-finding",
                severity=ItemSeverity.MINOR,
                category=IssueCategory.QUALITY,
                file_path="src/main.py",
                description="Grounded request finding",
            )],
        )

        ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository, mock_changeset_fetcher,
            mock_review_context_factory, mock_llm_review,
            mock_review_publisher,
            logger=FakeLogger(),
        )).execute(_request(cmd))

        mock_review_publisher.publish.assert_called_once()

    def test_new_review_request_event_without_active_reviewer_bypasses_same_sha_guard(
        self, mock_pr_repository, mock_changeset_fetcher,
        mock_review_context_factory, mock_llm_review, mock_review_publisher,
    ):
        sha = _sha()
        cmd = ReviewPullRequestCommand(
            pr_id=_pr_id(),
            head_sha=sha,
            title="Add feature X",
            review_requested=False,
            review_request_event_id=2,
        )
        existing = PullRequest(
            id=cmd.pr_id,
            title=cmd.title,
            head_sha=sha,
            last_review_request_event_id=1,
        ).add_review(_review(), sha)
        mock_pr_repository.find.return_value = existing
        mock_changeset_fetcher.fetch.return_value = _diff_fixture(
            cmd.pr_id, cmd.head_sha
        )
        mock_llm_review.review_prompt.return_value = _review(
            ReviewVerdict.APPROVED,
            items=[ReviewFinding(
                id="inactive-request-finding",
                severity=ItemSeverity.MINOR,
                category=IssueCategory.QUALITY,
                file_path="src/main.py",
                description="Grounded inactive request finding",
            )],
        )

        ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository, mock_changeset_fetcher,
            mock_review_context_factory, mock_llm_review,
            mock_review_publisher,
            logger=FakeLogger(),
        )).execute(_request(cmd))

        mock_review_publisher.publish.assert_called_once()
    def test_dismissed_platform_review_bypasses_same_sha_guard(
        self, mock_pr_repository, mock_changeset_fetcher,
        mock_review_context_factory, mock_llm_review, mock_review_publisher,
    ):
        sha = _sha()
        cmd = ReviewPullRequestCommand(
            pr_id=_pr_id(),
            head_sha=sha,
            title="Add feature X",
            latest_review_id=7,
            latest_review_dismissed=True,
        )
        existing = PullRequest(
            id=cmd.pr_id,
            title=cmd.title,
            head_sha=sha,
            last_platform_review_id=7,
            last_platform_review_dismissed=False,
        ).add_review(_review(), sha)
        mock_pr_repository.find.return_value = existing
        mock_changeset_fetcher.fetch.return_value = _diff_fixture(
            cmd.pr_id, cmd.head_sha
        )
        mock_llm_review.review_prompt.return_value = _review(
            ReviewVerdict.APPROVED,
            items=[ReviewFinding(
                id="dismissed-review-finding",
                severity=ItemSeverity.MINOR,
                category=IssueCategory.QUALITY,
                file_path="src/main.py",
                description="Grounded dismissed review finding",
            )],
        )

        ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository, mock_changeset_fetcher,
            mock_review_context_factory, mock_llm_review,
            mock_review_publisher,
            logger=FakeLogger(),
        )).execute(_request(cmd))

        mock_review_publisher.publish.assert_called_once()
    def test_dismissed_platform_review_is_recorded_and_not_repeated(
        self, mock_pr_repository, mock_changeset_fetcher,
        mock_review_context_factory, mock_llm_review, mock_review_publisher,
    ):
        sha = _sha()
        cmd = ReviewPullRequestCommand(
            pr_id=_pr_id(),
            head_sha=sha,
            title="Add feature X",
            latest_review_id=7,
            latest_review_dismissed=True,
        )
        existing = PullRequest(
            id=cmd.pr_id,
            title=cmd.title,
            head_sha=sha,
            last_platform_review_id=7,
            last_platform_review_dismissed=False,
        ).add_review(_review(), sha)
        mock_pr_repository.find.return_value = existing
        mock_changeset_fetcher.fetch.return_value = _diff_fixture(
            cmd.pr_id, cmd.head_sha
        )
        mock_llm_review.review_prompt.return_value = _review(
            ReviewVerdict.APPROVED,
            items=[ReviewFinding(
                id="dismissal-record-finding",
                severity=ItemSeverity.MINOR,
                category=IssueCategory.QUALITY,
                file_path="src/main.py",
                description="Grounded dismissal finding",
            )],
        )

        service = ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository, mock_changeset_fetcher,
            mock_review_context_factory, mock_llm_review,
            mock_review_publisher,
            logger=FakeLogger(),
        ))
        first_result = service.execute(_request(cmd))
        saved = mock_pr_repository.save.call_args.args[0]
        mock_pr_repository.find.return_value = saved
        second_result = service.execute(_request(cmd))

        assert first_result.reviewed is True
        assert second_result.reviewed is False
        assert saved.last_platform_review_id == 7
        assert saved.last_platform_review_dismissed is True
        assert mock_review_publisher.publish.call_count == 1


    def test_no_re_review_when_review_requested_false(
        self, mock_pr_repository, mock_changeset_fetcher,
        mock_review_context_factory, mock_llm_review, mock_review_publisher,
    ):
        sha = _sha()
        cmd = ReviewPullRequestCommand(
            pr_id=_pr_id(),
            head_sha=sha,
            title="Add feature X",
            review_requested=False,
        )
        existing = PullRequest(
            id=cmd.pr_id, title=cmd.title, head_sha=sha,
        )
        existing = existing.add_review(_review(), sha)
        mock_pr_repository.find.return_value = existing

        ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository, mock_changeset_fetcher,
            mock_review_context_factory, mock_llm_review,
            mock_review_publisher,
            logger=FakeLogger(),
        )).execute(_request(cmd))

        mock_changeset_fetcher.fetch.assert_not_called()
        mock_review_context_factory.build.assert_not_called()
        mock_llm_review.review_prompt.assert_not_called()
        mock_review_publisher.publish.assert_not_called()
        mock_pr_repository.save.assert_called_once()

    def test_empty_diff_raises(
        self, mock_pr_repository, mock_changeset_fetcher,
        mock_review_context_factory, mock_llm_review, mock_review_publisher,
    ):
        mock_pr_repository.find.return_value = None
        mock_changeset_fetcher.fetch.return_value = PullRequestDiff(
            pr_id=_pr_id(),
            head_sha=_sha(),
            diff_content="   \n ",
        )
        svc = ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository,
            mock_changeset_fetcher,
            mock_review_context_factory,
            mock_llm_review,
            mock_review_publisher,
            logger=FakeLogger(),
        ))
        with pytest.raises(EmptyDiffError):
            svc.execute(_request(_cmd()))

    def test_existing_pr_new_sha_runs_full_flow(
        self, mock_pr_repository, mock_changeset_fetcher,
        mock_review_context_factory, mock_llm_review, mock_review_publisher,
    ):
        old, new = _sha("old111"), _sha("new222")
        cmd = _cmd(sha=new)
        existing = _pr(cmd.pr_id, old)
        existing = existing.add_review(_review(ReviewVerdict.CHANGES_REQUESTED), old)
        mock_pr_repository.find.return_value = existing
        mock_changeset_fetcher.fetch.return_value = _diff_fixture(
            cmd.pr_id, cmd.head_sha
        )
        mock_llm_review.review_prompt.return_value = _review(
            ReviewVerdict.APPROVED,
            items=[ReviewFinding(
                id="new-sha-finding",
                severity=ItemSeverity.MINOR,
                category=IssueCategory.QUALITY,
                file_path="src/main.py",
                description="Grounded new SHA finding",
            )],
        )

        ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository,
            mock_changeset_fetcher,
            mock_review_context_factory,
            mock_llm_review,
            mock_review_publisher,
            logger=FakeLogger(),
        )).execute(_request(cmd))

        mock_changeset_fetcher.fetch.assert_called_once()
        mock_review_context_factory.build.assert_called_once()
        mock_llm_review.review_prompt.assert_called_once()
        mock_review_publisher.publish.assert_called_once()

    def test_debug_logs_review_complete_summary(
        self, mock_pr_repository, mock_changeset_fetcher,
        mock_review_context_factory, mock_llm_review, mock_review_publisher,
    ):
        cmd = _cmd()
        diff = _diff_fixture(cmd.pr_id, cmd.head_sha)
        mock_pr_repository.find.return_value = None
        mock_changeset_fetcher.fetch.return_value = diff
        mock_llm_review.review_prompt.return_value = _review(
            ReviewVerdict.CHANGES_REQUESTED,
            items=[ReviewFinding(
                id="summary-finding",
                severity=ItemSeverity.MAJOR,
                category=IssueCategory.QUALITY,
                file_path="src/main.py",
                description="Grounded summary finding",
            )],
        )
        logger = FakeLoggerPort()

        ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository,
            mock_changeset_fetcher,
            mock_review_context_factory,
            mock_llm_review,
            mock_review_publisher,
            logger=logger,
        )).execute(_request(cmd))

        summaries = [
            message for level, message in logger.calls
            if level == "debug" and "REVIEW COMPLETE" in message
        ]
        assert len(summaries) == 1
        assert "verdict=changes_requested" in summaries[0]
        assert "items=1" in summaries[0]

    def test_review_complete_summary_always_uses_port_debug_call(
        self, mock_pr_repository, mock_changeset_fetcher,
        mock_review_context_factory, mock_llm_review, mock_review_publisher,
    ):
        cmd = _cmd()
        diff = _diff_fixture(cmd.pr_id, cmd.head_sha)
        mock_pr_repository.find.return_value = None
        mock_changeset_fetcher.fetch.return_value = diff
        mock_llm_review.review_prompt.return_value = _review(
            items=[ReviewFinding(
                id="port-debug-finding",
                severity=ItemSeverity.MINOR,
                category=IssueCategory.QUALITY,
                file_path="src/main.py",
                description="Grounded port debug finding",
            )],
        )
        logger = FakeLoggerPort()

        ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository,
            mock_changeset_fetcher,
            mock_review_context_factory,
            mock_llm_review,
            mock_review_publisher,
            logger=logger,
        )).execute(_request(cmd))

        summaries = [
            message for level, message in logger.calls
            if level == "debug" and "REVIEW COMPLETE" in message
        ]
        assert len(summaries) == 1

    def test_review_complete_summary_not_logged_when_skipped(
        self, mock_pr_repository, mock_changeset_fetcher,
        mock_review_context_factory, mock_llm_review, mock_review_publisher,
    ):
        cmd = _cmd()
        existing = _pr(cmd.pr_id, cmd.head_sha)
        existing = existing.add_review(_review(), cmd.head_sha)
        mock_pr_repository.find.return_value = existing
        logger = FakeLoggerPort()

        ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository,
            mock_changeset_fetcher,
            mock_review_context_factory,
            mock_llm_review,
            mock_review_publisher,
            logger=logger,
        )).execute(_request(cmd))

        summaries = [
            message for _level, message in logger.calls
            if "REVIEW COMPLETE" in message
        ]
        assert len(summaries) == 0


    def test_prompt_from_factory_is_sent_to_llm(
        self, mock_pr_repository, mock_changeset_fetcher,
        mock_review_context_factory, mock_llm_review, mock_review_publisher,
    ):
        cmd = _cmd()
        diff = _diff_fixture(cmd.pr_id, cmd.head_sha)
        mock_pr_repository.find.return_value = None
        mock_changeset_fetcher.fetch.return_value = diff
        prompt = ComposedPrompt(
            content="You are a code reviewer.\n\nReview this diff:\n+code",
            fragments_used=["solid", "python-errors"],
            total_tokens=100,
        )
        mock_review_context_factory.build.return_value = prompt
        mock_llm_review.review_prompt.return_value = _review(
            items=[ReviewFinding(
                id="prompt-finding",
                severity=ItemSeverity.MINOR,
                category=IssueCategory.QUALITY,
                file_path="src/main.py",
                description="Grounded prompt finding",
            )],
        )

        ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository,
            mock_changeset_fetcher,
            mock_review_context_factory,
            mock_llm_review,
            mock_review_publisher,
            logger=FakeLogger(),
        )).execute(_request(cmd))

        mock_review_context_factory.build.assert_called_once()
        args, _ = mock_llm_review.review_prompt.call_args
        assert args[0] is prompt

    def test_factory_receives_diff_in_build_call(
        self, mock_pr_repository, mock_changeset_fetcher,
        mock_review_context_factory, mock_llm_review, mock_review_publisher,
    ):
        cmd = _cmd()
        diff = _diff_fixture(cmd.pr_id, cmd.head_sha)
        mock_pr_repository.find.return_value = None
        mock_changeset_fetcher.fetch.return_value = diff
        mock_llm_review.review_prompt.return_value = _review(
            items=[ReviewFinding(
                id="diff-finding",
                severity=ItemSeverity.MINOR,
                category=IssueCategory.QUALITY,
                file_path="src/main.py",
                description="Grounded diff finding",
            )],
        )

        ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository,
            mock_changeset_fetcher,
            mock_review_context_factory,
            mock_llm_review,
            mock_review_publisher,
            logger=FakeLogger(),
        )).execute(_request(cmd))

        mock_review_context_factory.build.assert_called_once()
        args, _ = mock_review_context_factory.build.call_args
        pr_id_arg, build_diff = args[0], args[1]
        assert build_diff is diff
        assert "diff --git" in build_diff.diff_content
        assert pr_id_arg == cmd.pr_id

    def test_adds_concrete_finding_for_noisy_info_log_when_llm_misses_it(
        self, mock_pr_repository, mock_changeset_fetcher,
        mock_review_context_factory, mock_llm_review, mock_review_publisher,
    ):
        cmd = _cmd()
        diff = PullRequestDiff(
            pr_id=cmd.pr_id,
            head_sha=cmd.head_sha,
            diff_content=(
                "diff --git a/src/client.py b/src/client.py\n"
                "+++ b/src/client.py\n"
                "@@ -1,2 +1,3 @@\n"
                '+        logger.info("GET %s params=%s", url, params)\n'
            ),
        )
        mock_pr_repository.find.return_value = None
        mock_changeset_fetcher.fetch.return_value = diff
        mock_llm_review.review_prompt.return_value = _review(
            ReviewVerdict.APPROVED
        )

        ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository,
            mock_changeset_fetcher,
            mock_review_context_factory,
            mock_llm_review,
            mock_review_publisher,
            logger=FakeLogger(),
        )).execute(_request(cmd))

        _, kwargs = mock_review_publisher.publish.call_args
        review = kwargs.get("review") or mock_review_publisher.publish.call_args.args[1]
        assert len(review.items) == 1
        assert review.items[0].id
        assert review.items[0].file_path == "src/client.py"
        assert review.items[0].current_code == (
            '        logger.info("GET %s params=%s", url, params)'
        )
        assert review.items[0].suggested_fix == (
            '        logger.debug("GET %s params=%s", url, params)'
        )

    def test_adds_noisy_log_findings_before_llm_findings(
        self, mock_pr_repository, mock_changeset_fetcher,
        mock_review_context_factory, mock_llm_review, mock_review_publisher,
    ):
        cmd = _cmd()
        diff = PullRequestDiff(
            pr_id=cmd.pr_id,
            head_sha=cmd.head_sha,
            diff_content=(
                "diff --git a/src/client.py b/src/client.py\n"
                "+++ b/src/client.py\n"
                "@@ -1,2 +1,3 @@\n"
                '+        logger.info("GET %s params=%s", url, params)\n'
            ),
        )
        llm_review = CodeReview(
            verdict=ReviewVerdict.APPROVED,
            summary="LLM finding",
            items=[
                ReviewFinding(id="id-1",
                    severity="minor",
                    category="quality",
                    file_path="src/other.py",
                    description="existing",
                    current_code="x = 1",
                    suggested_fix="x = 2",
                )
            ],
            reason="test reason",
            model_used="test model",
        )
        mock_pr_repository.find.return_value = None
        mock_changeset_fetcher.fetch.return_value = diff
        mock_llm_review.review_prompt.return_value = llm_review

        ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository,
            mock_changeset_fetcher,
            mock_review_context_factory,
            mock_llm_review,
            mock_review_publisher,
            logger=FakeLogger(),
        )).execute(_request(cmd))

        args, _ = mock_review_publisher.publish.call_args
        review = args[1]
        assert len(review.items) == 2
        assert review.items[0].file_path == "src/client.py"
        assert review.items[1].file_path == "src/other.py"

    def test_skips_log_info_without_noisy_marker(
        self, mock_pr_repository, mock_changeset_fetcher,
        mock_review_context_factory, mock_llm_review, mock_review_publisher,
    ):
        """A clean approved model result is published without a deterministic finding."""
        cmd = _cmd()
        diff = PullRequestDiff(
            pr_id=cmd.pr_id,
            head_sha=cmd.head_sha,
            diff_content=(
                "diff --git a/src/client.py b/src/client.py\n"
                "+++ b/src/client.py\n"
                "@@ -1,2 +1,3 @@\n"
                '+        logger.info("processing complete without markers")\n'
            ),
        )
        mock_pr_repository.find.return_value = None
        mock_changeset_fetcher.fetch.return_value = diff
        mock_llm_review.review_prompt.return_value = _review(
            ReviewVerdict.APPROVED
        )

        result = ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository,
            mock_changeset_fetcher,
            mock_review_context_factory,
            mock_llm_review,
            mock_review_publisher,
            logger=FakeLogger(),
        )).execute(_request(cmd))

        assert result.reviewed is True
        mock_review_publisher.publish.assert_called_once()

    def test_limits_noisy_log_findings_to_five(
        self, mock_pr_repository, mock_changeset_fetcher,
        mock_review_context_factory, mock_llm_review, mock_review_publisher,
    ):
        """Noisy log detection caps at 5 findings."""
        cmd = _cmd()
        diff = PullRequestDiff(
            pr_id=cmd.pr_id,
            head_sha=cmd.head_sha,
            diff_content=(
                "diff --git a/src/app.py b/src/app.py\n"
                "+++ b/src/app.py\n"
                "@@ -1,10 +1,10 @@\n"
                '+        logger.info("GET %s", url)\n'
                '+        logger.info("POST %s", url)\n'
                '+        logger.info("return: %s", result)\n'
                '+        logger.info("keys=%s", data.keys())\n'
                '+        logger.info("chars=%s", text)\n'
                '+        logger.info("tokens=%s", tokens)\n'
            ),
        )
        mock_pr_repository.find.return_value = None
        mock_changeset_fetcher.fetch.return_value = diff
        mock_llm_review.review_prompt.return_value = _review(
            ReviewVerdict.APPROVED
        )

        ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository,
            mock_changeset_fetcher,
            mock_review_context_factory,
            mock_llm_review,
            mock_review_publisher,
            logger=FakeLogger(),
        )).execute(_request(cmd))

        args, _ = mock_review_publisher.publish.call_args
        review = args[1]
        assert len(review.items) == 5

    def test_preserves_changes_requested_verdict_when_adding_deterministic_findings(
        self, mock_pr_repository, mock_changeset_fetcher,
        mock_review_context_factory, mock_llm_review, mock_review_publisher,
    ):
        """LLM returns CHANGES_REQUESTED + diff triggers noisy-log detection
        → verdict stays CHANGES_REQUESTED after _add_deterministic_findings."""
        cmd = _cmd()
        diff = PullRequestDiff(
            pr_id=cmd.pr_id,
            head_sha=cmd.head_sha,
            diff_content=(
                "diff --git a/src/client.py b/src/client.py\n"
                "+++ b/src/client.py\n"
                "@@ -1,2 +1,3 @@\n"
                '+        logger.info("GET %s params=%s", url, params)\n'
            ),
        )
        llm_review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            summary="Needs work",
            items=[
                ReviewFinding(id="id-1",
                    severity="blocker",
                    category="bug",
                    file_path="src/other.py",
                    description="Null dereference",
                    current_code="x = None; x.foo()",
                    suggested_fix="guard with if x is not None",
                ),
                ReviewFinding(id="id-2",
                    severity="major",
                    category="quality",
                    file_path="src/other.py",
                    description="Magic number",
                    current_code="sleep(300)",
                    suggested_fix="sleep(TIMEOUT)",
                ),
                ReviewFinding(id="id-3",
                    severity="minor",
                    category="style",
                    file_path="src/other.py",
                    description="Bad variable name",
                    current_code="x = 1",
                    suggested_fix="count = 1",
                ),
                ReviewFinding(id="id-4",
                    severity="minor",
                    category="quality",
                    file_path="src/other.py",
                    description="Unused import",
                    current_code="import os",
                    suggested_fix="",
                ),
            ],
            reason="test reason",
            model_used="test model",
        )
        mock_pr_repository.find.return_value = None
        mock_changeset_fetcher.fetch.return_value = diff
        mock_llm_review.review_prompt.return_value = llm_review

        ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository,
            mock_changeset_fetcher,
            mock_review_context_factory,
            mock_llm_review,
            mock_review_publisher,
            logger=FakeLogger(),
        )).execute(_request(cmd))

        args, _ = mock_review_publisher.publish.call_args
        review = args[1]
        assert review.verdict == ReviewVerdict.CHANGES_REQUESTED, (
            f"Expected CHANGES_REQUESTED but got {review.verdict}"
        )
        assert len(review.items) == 5, (
            f"Expected 5 items (4 LLM + 1 deterministic), got {len(review.items)}"
        )

    def test_published_review_has_unique_ids_when_llm_duplicates(
        self, mock_pr_repository, mock_changeset_fetcher,
        mock_review_context_factory, mock_llm_review, mock_review_publisher,
    ):
        """The guard rewrites duplicate/empty LLM ids and keeps publish/persist in sync."""
        cmd = _cmd()
        diff = PullRequestDiff(
            pr_id=cmd.pr_id,
            head_sha=cmd.head_sha,
            diff_content=(
                "diff --git a/src/client.py b/src/client.py\n"
                "+++ b/src/client.py\n"
                "@@ -1,2 +1,3 @@\n"
                '+        x = resolve(url, params)\n'
            ),
        )
        llm_review = CodeReview(
            verdict=ReviewVerdict.APPROVED,
            summary="LLM finding",
            items=[
                ReviewFinding(id="dup",
                    severity="minor",
                    category="quality",
                    file_path="src/other.py",
                    description="one",
                    current_code="x = 1",
                    suggested_fix="x = 2",
                ),
                ReviewFinding(id="dup",
                    severity="minor",
                    category="quality",
                    file_path="src/other.py",
                    description="two",
                    current_code="y = 1",
                    suggested_fix="y = 2",
                ),
                ReviewFinding(id="",
                    severity="minor",
                    category="quality",
                    file_path="src/other.py",
                    description="three",
                    current_code="z = 1",
                    suggested_fix="z = 2",
                ),
            ],
            reason="test reason",
            model_used="test model",
        )
        mock_pr_repository.find.return_value = None
        mock_changeset_fetcher.fetch.return_value = diff
        mock_llm_review.review_prompt.return_value = llm_review

        ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository,
            mock_changeset_fetcher,
            mock_review_context_factory,
            mock_llm_review,
            mock_review_publisher,
            logger=FakeLogger(),
        )).execute(_request(cmd))

        args, _ = mock_review_publisher.publish.call_args
        review = args[1]
        assert len({item.id for item in review.items}) == len(review.items)
        assert all(item.id for item in review.items)

        saved_pr = mock_pr_repository.save.call_args.args[0]
        saved_items = saved_pr.reviews[-1].items
        assert {item.id for item in saved_items} == {item.id for item in review.items}


    def test_republishes_prior_items_and_keeps_open_blocker_blocking(
        self,
        mock_pr_repository,
        mock_changeset_fetcher,
        mock_review_context_factory,
        mock_llm_review,
        mock_review_publisher,
    ) -> None:
        blocking = ReviewFinding(
            id="block-1",
            severity=ItemSeverity.MAJOR,
            category=IssueCategory.BUG,
            file_path="src/app.py",
            description="Handle the failure path",
        )
        prior = _pr(_pr_id(), _sha("old111")).add_review(
            _review(ReviewVerdict.CHANGES_REQUESTED, [blocking]),
            _sha("old111"),
        ).with_unresolved_blocking("block-1")
        cmd = _cmd(pr_id=prior.id, sha=_sha("new222"))
        mock_pr_repository.find.return_value = prior
        mock_changeset_fetcher.fetch.return_value = _diff_fixture(
            cmd.pr_id, cmd.head_sha,
        )
        mock_llm_review.review_prompt.return_value = _review(
            ReviewVerdict.APPROVED,
        )

        ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository,
            mock_changeset_fetcher,
            mock_review_context_factory,
            mock_llm_review,
            mock_review_publisher,
            logger=FakeLogger(),
        )).execute(_request(cmd))

        published = mock_review_publisher.publish.call_args.args[1]
        assert [item.id for item in published.items] == ["block-1"]
        assert published.items[0].status is ReviewFindingStatus.OPEN
        assert published.verdict == ReviewVerdict.CHANGES_REQUESTED
        saved_pr = mock_pr_repository.save.call_args.args[0]
        assert saved_pr.unresolved_blocking_ids == frozenset({"block-1"})

    def test_ignores_unverified_resolved_status_from_current_review(
        self,
        mock_pr_repository,
        mock_changeset_fetcher,
        mock_review_context_factory,
        mock_llm_review,
        mock_review_publisher,
    ) -> None:
        blocking = ReviewFinding(
            id="block-1",
            severity=ItemSeverity.MAJOR,
            category=IssueCategory.BUG,
            file_path="src/app.py",
            description="Handle the failure path",
        )
        prior = _pr(_pr_id(), _sha("old111")).add_review(
            _review(ReviewVerdict.CHANGES_REQUESTED, [blocking]),
            _sha("old111"),
        ).with_unresolved_blocking("block-1")
        resolved = ReviewFinding(
            id="block-1",
            severity=ItemSeverity.MAJOR,
            category=IssueCategory.BUG,
            file_path="src/app.py",
            description="Handle the failure path",
            status=ReviewFindingStatus.RESOLVED,
        )
        cmd = _cmd(pr_id=prior.id, sha=_sha("new222"))
        mock_pr_repository.find.return_value = prior
        mock_changeset_fetcher.fetch.return_value = _diff_fixture(
            cmd.pr_id, cmd.head_sha,
        )
        mock_llm_review.review_prompt.return_value = _review(
            ReviewVerdict.APPROVED, [resolved],
        )

        ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository,
            mock_changeset_fetcher,
            mock_review_context_factory,
            mock_llm_review,
            mock_review_publisher,
            logger=FakeLogger(),
        )).execute(_request(cmd))

        published = mock_review_publisher.publish.call_args.args[1]
        assert [item.id for item in published.items] == ["block-1"]
        assert published.items[0].status is ReviewFindingStatus.OPEN
        assert published.verdict == ReviewVerdict.CHANGES_REQUESTED
        saved_pr = mock_pr_repository.save.call_args.args[0]
        assert saved_pr.unresolved_blocking_ids == frozenset({"block-1"})

    def test_republishes_prior_items_and_suggestions_until_audit_closes_them(
        self,
        mock_pr_repository,
        mock_changeset_fetcher,
        mock_review_context_factory,
        mock_llm_review,
        mock_review_publisher,
    ) -> None:
        prior_item = ReviewFinding(
            id="item-1",
            severity=ItemSeverity.MAJOR,
            category=IssueCategory.BUG,
            file_path="src/app.py",
            description="Handle the failure path",
        )
        prior_suggestion = ReviewFinding(
            id="suggestion-1",
            severity=ItemSeverity.INFO,
            category=IssueCategory.STYLE,
            file_path="src/app.py",
            description="Consider a clearer name",
        )
        prior_review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            items=[prior_item],
            suggestions=[prior_suggestion],
            summary="Needs changes",
            model_used="test",
            reason="test reason",
        )
        prior = _pr(_pr_id(), _sha("old111")).add_review(
            prior_review,
            _sha("old111"),
        )
        cmd = _cmd(pr_id=prior.id, sha=_sha("new222"))
        mock_pr_repository.find.return_value = prior
        mock_changeset_fetcher.fetch.return_value = _diff_fixture(
            cmd.pr_id, cmd.head_sha,
        )
        mock_llm_review.review_prompt.return_value = _review(
            ReviewVerdict.APPROVED,
        )

        ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository,
            mock_changeset_fetcher,
            mock_review_context_factory,
            mock_llm_review,
            mock_review_publisher,
            logger=FakeLogger(),
        )).execute(_request(cmd))

        published = mock_review_publisher.publish.call_args.args[1]

        assert [item.id for item in published.items] == ["item-1"]
        assert [item.id for item in published.suggestions] == ["suggestion-1"]
        assert published.items[0].status is ReviewFindingStatus.OPEN

    def test_reclassifies_recurrence_as_a_new_record(
        self,
        mock_pr_repository,
        mock_changeset_fetcher,
        mock_review_context_factory,
        mock_llm_review,
        mock_review_publisher,
    ) -> None:
        prior_suggestion = ReviewFinding(
            id="shared-1",
            severity=ItemSeverity.INFO,
            category=IssueCategory.STYLE,
            file_path="src/app.py",
            description="Consider a clearer name",
        )
        prior_review = CodeReview(
            items=[],
            verdict=ReviewVerdict.APPROVED,
            suggestions=[prior_suggestion],
            summary="Looks good",
            model_used="test",
            reason="test reason",
        )
        prior = _pr(_pr_id(), _sha("old111")).add_review(
            prior_review,
            _sha("old111"),
        )
        reclassified = ReviewFinding(
            id="shared-1",
            severity=ItemSeverity.MINOR,
            category=IssueCategory.BUG,
            file_path="src/app.py",
            description="Handle the failure path",
        )
        current_review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            items=[reclassified],
            summary="Needs changes",
            model_used="test",
            reason="test reason",
        )
        cmd = _cmd(pr_id=prior.id, sha=_sha("new222"))
        mock_pr_repository.find.return_value = prior
        mock_changeset_fetcher.fetch.return_value = _diff_fixture(
            cmd.pr_id, cmd.head_sha,
        )
        mock_llm_review.review_prompt.return_value = current_review

        ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository,
            mock_changeset_fetcher,
            mock_review_context_factory,
            mock_llm_review,
            mock_review_publisher,
            logger=FakeLogger(),
        )).execute(_request(cmd))

        published = mock_review_publisher.publish.call_args.args[1]

        assert published.items[0].id != "shared-1"
        assert [item.id for item in published.suggestions] == ["shared-1"]
    def test_duration_starts_after_eligibility_and_stops_after_publish(
        self,
        mock_pr_repository,
        mock_changeset_fetcher,
        mock_review_context_factory,
        mock_llm_review,
        mock_review_publisher,
        monkeypatch,
    ):
        cmd = _cmd()
        diff = _diff_fixture(cmd.pr_id, cmd.head_sha)
        events = []
        timestamps = iter([10.0, 13.5])

        def now():
            events.append("stopwatch")
            return next(timestamps)

        def needs_review(service, command, pull_request):
            events.append("eligibility")
            return True

        mock_pr_repository.find.return_value = None
        mock_changeset_fetcher.fetch.return_value = diff
        mock_llm_review.review_prompt.return_value = _review(
            ReviewVerdict.APPROVED,
            items=[ReviewFinding(
                id="duration-finding",
                severity=ItemSeverity.MINOR,
                category=IssueCategory.QUALITY,
                file_path="src/main.py",
                description="Grounded duration finding",
            )],
        )
        mock_review_publisher.publish.side_effect = (
            lambda *arguments: events.append("publish")
        )
        monkeypatch.setattr(
            "pr_auto_reviewer.application.services.review_preparation.time.perf_counter",
            now,
        )
        monkeypatch.setattr(ReviewEligibility, "check", needs_review)

        result = ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository,
            mock_changeset_fetcher,
            mock_review_context_factory,
            mock_llm_review,
            mock_review_publisher,
            logger=FakeLogger(),
        )).execute(_request(cmd))

        assert result == ReviewPullRequestResponse(
            reviewed=True,
            duration_seconds=3.5,
        )
        assert events == ["eligibility", "stopwatch", "publish", "stopwatch"]

    def test_duration_is_not_started_when_review_is_not_required(
        self,
        mock_pr_repository,
        monkeypatch,
    ):
        cmd = _cmd()
        clock = MagicMock(return_value=10.0)
        mock_pr_repository.find.return_value = _pr(cmd.pr_id, cmd.head_sha)
        monkeypatch.setattr(
            ReviewEligibility,
            "check",
            lambda _policy, _command, _pull_request: False,
        )

        result = ReviewPullRequestService(ReviewPullRequestDependencies(
            mock_pr_repository,
            MagicMock(),
            MagicMock(),
            MagicMock(),
            MagicMock(),
            logger=FakeLogger(),
        )).execute(_request(cmd))

        assert result == ReviewPullRequestResponse(
            reviewed=False,
            duration_seconds=None,
        )
        clock.assert_not_called()

    def test_multi_phase_review_allows_empty_model(self, mock_pr_repository,
        mock_changeset_fetcher, mock_review_context_factory, mock_llm_review,
        mock_review_publisher,
    ):
        cmd = _cmd()
        diff = replace(_diff_fixture(cmd.pr_id, cmd.head_sha), clone_path=Path("/repo"))
        command_bus = MagicMock()
        expected = _review()
        command_bus.dispatch.return_value = expected
        mock_llm_review._resolve_model.return_value = ""
        dependencies = ReviewPullRequestDependencies(
            mock_pr_repository,
            mock_changeset_fetcher,
            mock_review_context_factory,
            mock_llm_review,
            mock_review_publisher,
            command_bus=command_bus,
            plan=ReviewPlan(phases=(), methodology="test"),
            logger=FakeLogger(),
        )

        result = ReviewRunner(
            dependencies,
            ReviewHistoryPolicy(),
        ).run(
            PreparedReview(
                _pr(cmd.pr_id, cmd.head_sha),
                True,
                0.0,
                diff,
                ReviewAuditResult(items=(), suggestions=(), lifecycles=()),
                ComposedPrompt(
                    content="review",
                    total_tokens=1,
                    fragments_used=[],
                    repo_path="/repo",
                ),
            ),
            cmd,
        )

        assert result is expected
        dispatched = command_bus.dispatch.call_args.args[0]
        assert dispatched.model == ""
