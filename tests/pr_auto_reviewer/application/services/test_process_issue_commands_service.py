"""Application-layer tests for ProcessIssueCommandsService."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from pr_auto_reviewer.application.dtos.requests.process_issue_commands_request import (
    ProcessIssueCommandsRequest,
)
from pr_auto_reviewer.application.services.process_issue_commands_service import (
    ProcessIssueCommandsService,
)
from pr_auto_reviewer.domain.entities.issue import Issue
from pr_auto_reviewer.domain.entities.pull_request import PullRequest
from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.exceptions import (
    IssueCreationError,
    PullRequestNotFoundError,
)
from pr_auto_reviewer.domain.messages.commands.register_issue_command import (
    RegisterIssueCommand,
)
from pr_auto_reviewer.domain.services.issue_command_parser import (
    IssueCommandParser,
)
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.comment_id import CommentId
from pr_auto_reviewer.domain.value_objects.commit_sha import CommitSha
from pr_auto_reviewer.domain.value_objects.issue_category import IssueCategory
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity
from pr_auto_reviewer.domain.value_objects.pr_comment import PrComment
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId
from pr_auto_reviewer.domain.value_objects.review_finding_status import (
    ReviewFindingStatus,
)
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict
from pr_auto_reviewer.infrastructure.command_bus.in_memory_command_bus import (
    InMemoryCommandBus,
)
from tests.fakes.fake_logger import FakeLogger


class FakePullRequestRepository:
    """Fake PR repository that exposes saved state for assertions."""

    def __init__(self, initial: PullRequest | None = None) -> None:
        self._pr = initial
        self.save_calls: list[PullRequest] = []

    def find(self, pr_id: PullRequestId) -> PullRequest | None:
        return self._pr

    def claim_comment(
        self, pr_id: PullRequestId, comment_id: CommentId
    ) -> PullRequest | None:
        current = self.find(pr_id)
        if current is None or current.is_comment_processed(comment_id):
            return None
        claimed = current.mark_comment_processed(comment_id)
        self.save(claimed)
        return claimed

    def save(self, pr: PullRequest) -> None:
        self.save_calls.append(pr)
        self._pr = pr

    def reset(self) -> None:
        self._pr = None


class FailFirstSaveRepository(FakePullRequestRepository):
    """Fails the first persistence attempt, then stores later updates."""

    def __init__(self, initial: PullRequest) -> None:
        super().__init__(initial)
        self._failed = False

    def save(self, pr: PullRequest) -> None:
        if not self._failed:
            self._failed = True
            raise RuntimeError("temporary persistence failure")
        super().save(pr)


class FakeCommentReader:
    """Fake reader returning a preconfigured comment list."""

    def __init__(self, comments: list[PrComment]) -> None:
        self._comments = comments
        self.get_comments_calls: list[PullRequestId] = []

    def get_comments(self, pr_id: PullRequestId) -> list[PrComment]:
        self.get_comments_calls.append(pr_id)
        return list(self._comments)


class FakeCommentPublisher:
    """Fake publisher recording post bodies."""

    def __init__(self, error: Exception | None = None) -> None:
        self._error = error
        self.post_calls: list[tuple[PullRequestId, str]] = []

    def post(self, pr_id: PullRequestId, body: str) -> None:
        if self._error is not None:
            raise self._error
        self.post_calls.append((pr_id, body))

class RecordingCommandBus:
    def __init__(self) -> None:
        self.commands: list[object] = []

    def dispatch(self, command: object) -> None:
        self.commands.append(command)


class TestProcessIssueCommandsService:
    @pytest.fixture
    def _item(self) -> ReviewFinding:
        return ReviewFinding(
            id="id-1",
            severity=ItemSeverity.MINOR,
            category=IssueCategory.BUG,
            file_path="x.py",
            description="broken code",
        )

    @pytest.fixture
    def _pr_id(self) -> PullRequestId:
        return PullRequestId(repository="owner/repo", number=42)

    @pytest.fixture
    def _pr_with_review(
        self, _pr_id: PullRequestId, _sha: CommitSha, _item: ReviewFinding
    ) -> PullRequest:
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="Found issues",
            summary="Review summary",
            model_used="model",
            items=[_item],
        )
        return PullRequest(id=_pr_id, title="Test PR", head_sha=_sha).add_review(
            review, _sha
        )

    @pytest.fixture
    def _sha(self) -> CommitSha:
        return CommitSha(value="abc1234")

    def _request(self, pr_id: PullRequestId) -> ProcessIssueCommandsRequest:
        return ProcessIssueCommandsRequest(
            repository=pr_id.repository,
            pull_request_number=pr_id.number,
        )

    def test_blocking_only_dismissal_rejects_without_side_effects(
        self, _pr_id: PullRequestId, _sha: CommitSha
    ) -> None:
        blocking = ReviewFinding(
            id="blocking-1",
            severity=ItemSeverity.CRITICAL,
            category=IssueCategory.SECURITY,
            file_path="x.py",
            description="Fix this security issue",
        )
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="Found a blocking issue",
            summary="Review summary",
            model_used="model",
            items=[blocking],
        )
        pr = PullRequest(id=_pr_id, title="Test PR", head_sha=_sha).add_review(
            review, _sha
        )
        fake_repo = FakePullRequestRepository(pr)
        publisher = FakeCommentPublisher()
        command_bus = RecordingCommandBus()
        fake_reader = FakeCommentReader(
            [
                PrComment(
                    id=CommentId(value="dismiss-blocking"),
                    body="dismiss blocking-1",
                    created_at=datetime(2025, 1, 1, tzinfo=UTC),
                )
            ]
        )
        service = ProcessIssueCommandsService(
            pr_repository=fake_repo,
            comment_reader=fake_reader,
            comment_publisher=publisher,
            issue_command_parser=IssueCommandParser(),
            command_bus=command_bus,
            logger=FakeLogger(),
        )

        service.execute(self._request(_pr_id))

        saved = fake_repo.save_calls[0]
        assert saved.dismissed_item_ids == frozenset()
        assert saved.created_issue_item_ids == frozenset()
        assert saved.latest_review_findings()[0].status is ReviewFindingStatus.CREATED
        assert command_bus.commands == []
        assert len(publisher.post_calls) == 1
        assert "Cannot dismiss review items" in publisher.post_calls[0][1]

    def test_creates_issues_for_multiple_non_blocking_item_ids(
        self, _pr_id: PullRequestId, _sha: CommitSha
    ) -> None:
        items = [
            ReviewFinding(
                id="suggestion-1",
                severity=ItemSeverity.MINOR,
                category=IssueCategory.STYLE,
                file_path="x.py",
                description="Simplify this branch",
            ),
            ReviewFinding(
                id="suggestion-2",
                severity=ItemSeverity.MINOR,
                category=IssueCategory.STYLE,
                file_path="y.py",
                description="Rename this variable",
            ),
        ]
        review = CodeReview(
            items=[],
            verdict=ReviewVerdict.APPROVED,
            reason="No blocking issues",
            summary="Suggestions available",
            model_used="model",
            suggestions=items,
        )
        pr = PullRequest(id=_pr_id, title="Test PR", head_sha=_sha).add_review(
            review, _sha
        )
        fake_repo = FakePullRequestRepository(pr)
        fake_reader = FakeCommentReader(
            [
                PrComment(
                    id=CommentId(value="c1"),
                    body="create issue suggestion-1, suggestion-2",
                    created_at=datetime(2025, 1, 1, tzinfo=UTC),
                )
            ]
        )
        fake_publisher = FakeCommentPublisher()
        bus = InMemoryCommandBus()
        dispatched: list[RegisterIssueCommand] = []

        def handle_register(command: RegisterIssueCommand) -> Issue:
            dispatched.append(command)
            return Issue(
                id=len(dispatched),
                repository="owner/repo",
                title="title",
                body="body",
                source_pr_id=_pr_id,
                source_item_id=command.issue_id,
            )

        bus.register(RegisterIssueCommand, handle_register)
        service = ProcessIssueCommandsService(
            pr_repository=fake_repo,
            comment_reader=fake_reader,
            comment_publisher=fake_publisher,
            issue_command_parser=IssueCommandParser(),
            command_bus=bus,
            logger=FakeLogger(),
        )

        service.execute(self._request(_pr_id))

        assert [command.issue_id for command in dispatched] == [
            "suggestion-1", "suggestion-2",
        ]
        assert fake_repo.save_calls[0].created_issue_item_ids == frozenset(
            {"suggestion-1", "suggestion-2"}
        )

    def test_dismissal_does_not_close_external_issue_or_create_issue_id(
        self, _pr_id: PullRequestId, _sha: CommitSha
    ) -> None:
        """Dismissal only records aggregate state and never dispatches creation."""
        suggestion = ReviewFinding(
            id="suggestion-1",
            severity=ItemSeverity.MINOR,
            category=IssueCategory.STYLE,
            file_path="x.py",
            description="Simplify this branch",
        )
        review = CodeReview(
            items=[],
            verdict=ReviewVerdict.APPROVED,
            reason="No blocking issues",
            summary="Suggestions available",
            model_used="model",
            suggestions=[suggestion],
        )
        pr = PullRequest(id=_pr_id, title="Test PR", head_sha=_sha).add_review(
            review, _sha
        )
        fake_repo = FakePullRequestRepository(pr)
        fake_reader = FakeCommentReader(
            [
                PrComment(
                    id=CommentId(value="dismiss-one"),
                    body="dismiss suggestion-1",
                    created_at=datetime(2025, 1, 1, tzinfo=UTC),
                )
            ]
        )
        publisher = FakeCommentPublisher()
        bus = InMemoryCommandBus()

        service = ProcessIssueCommandsService(
            pr_repository=fake_repo,
            comment_reader=fake_reader,
            comment_publisher=publisher,
            issue_command_parser=IssueCommandParser(),
            command_bus=bus,
            logger=FakeLogger(),
        )

        service.execute(self._request(_pr_id))

        saved = fake_repo.save_calls[0]
        assert saved.dismissed_item_ids == frozenset({"suggestion-1"})
        assert saved.created_issue_item_ids == frozenset()
        assert "Dismissed" in publisher.post_calls[0][1]

    def test_does_not_create_duplicate_issue_for_repeated_item_commands(
        self,
        _pr_id: PullRequestId,
        _sha: CommitSha,
        _pr_with_review: PullRequest,
        _item: ReviewFinding,
    ) -> None:
        fake_repo = FakePullRequestRepository(_pr_with_review)
        fake_reader = FakeCommentReader(
            [
                PrComment(
                    id=CommentId(value="c1"),
                    body=f"create issue {_item.id}",
                    created_at=datetime(2025, 1, 1, tzinfo=UTC),
                ),
                PrComment(
                    id=CommentId(value="c2"),
                    body=f"create issue {_item.id}",
                    created_at=datetime(2025, 1, 2, tzinfo=UTC),
                ),
            ]
        )
        fake_publisher = FakeCommentPublisher()
        bus = InMemoryCommandBus()
        dispatched: list[RegisterIssueCommand] = []

        def handle_register(command: RegisterIssueCommand) -> Issue:
            dispatched.append(command)
            return Issue(
                id=101,
                repository="owner/repo",
                title="title",
                body="body",
                source_pr_id=_pr_id,
                source_item_id=command.issue_id,
            )

        bus.register(RegisterIssueCommand, handle_register)
        service = ProcessIssueCommandsService(
            pr_repository=fake_repo,
            comment_reader=fake_reader,
            comment_publisher=fake_publisher,
            issue_command_parser=IssueCommandParser(),
            command_bus=bus,
            logger=FakeLogger(),
        )

        service.execute(self._request(_pr_id))

        assert [command.issue_id for command in dispatched] == [_item.id]

    def test_finalizes_failed_create_after_persisting_prior_comment(
        self, _pr_id: PullRequestId, _sha: CommitSha
    ) -> None:
        first_item = ReviewFinding(
            id="dismissable",
            severity=ItemSeverity.MINOR,
            category=IssueCategory.STYLE,
            file_path="x.py",
            description="Simplify this branch",
        )
        second_item = ReviewFinding(
            id="failing-create",
            severity=ItemSeverity.MINOR,
            category=IssueCategory.STYLE,
            file_path="y.py",
            description="Rename this variable",
        )
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="Found issues",
            summary="Review summary",
            model_used="model",
            items=[first_item, second_item],
        )
        pr = PullRequest(id=_pr_id, title="Test PR", head_sha=_sha).add_review(
            review, _sha
        )
        fake_repo = FakePullRequestRepository(pr)
        fake_reader = FakeCommentReader(
            [
                PrComment(
                    id=CommentId(value="dismiss-comment"),
                    body="dismiss dismissable",
                    created_at=datetime(2025, 1, 1, tzinfo=UTC),
                ),
                PrComment(
                    id=CommentId(value="create-comment"),
                    body="create issue failing-create",
                    created_at=datetime(2025, 1, 2, tzinfo=UTC),
                ),
            ]
        )
        fake_publisher = FakeCommentPublisher()
        bus = InMemoryCommandBus()

        def fail_register(command: RegisterIssueCommand) -> Issue:
            raise IssueCreationError(
                "owner/repo", 0, f"issue creation failed for {command.issue_id}",
            )

        bus.register(RegisterIssueCommand, fail_register)
        service = ProcessIssueCommandsService(
            pr_repository=fake_repo,
            comment_reader=fake_reader,
            comment_publisher=fake_publisher,
            issue_command_parser=IssueCommandParser(),
            command_bus=bus,
            logger=FakeLogger(),
        )

        service.execute(self._request(_pr_id))

        assert len(fake_repo.save_calls) == 2
        saved = fake_repo.save_calls[-1]
        assert saved.processed_comment_ids == frozenset(
            {CommentId(value="dismiss-comment"), CommentId(value="create-comment")}
        )
        assert saved.dismissed_item_ids == frozenset({"dismissable"})
        assert len(fake_publisher.post_calls) == 2
        assert "Could not create tracker issue" in fake_publisher.post_calls[-1][1]
        assert "`failing-create`" in fake_publisher.post_calls[-1][1]

    def test_host_does_not_affect_process_command_logic(
        self, _sha: CommitSha, _item: ReviewFinding
    ) -> None:
        for repository in ["owner/repo", "forgejo-owner/other-repo"]:
            pr_id = PullRequestId(repository=repository, number=42)
            review = CodeReview(
                verdict=ReviewVerdict.CHANGES_REQUESTED,
                reason="Found issues",
                summary="Review summary",
                model_used="model",
                items=[_item],
            )
            pr = PullRequest(id=pr_id, title="Test PR", head_sha=_sha).add_review(
                review, _sha
            )
            fake_repo = FakePullRequestRepository(pr)
            fake_reader = FakeCommentReader(
                [
                    PrComment(
                        id=CommentId(value="c1"),
                        body=f"create issue {_item.id}",
                        created_at=datetime(2025, 1, 1, tzinfo=UTC),
                    )
                ]
            )
            fake_publisher = FakeCommentPublisher()
            bus = InMemoryCommandBus()
            dispatched: list[RegisterIssueCommand] = []

            def handle_register(
                command: RegisterIssueCommand,
                *,
                commands: list[RegisterIssueCommand] = dispatched,
            ) -> Issue:
                commands.append(command)
                return Issue(
                    id=1,
                    repository=command.pr_id.repository,
                    title="t",
                    body="b",
                    source_pr_id=command.pr_id,
                    source_item_id=command.issue_id,
                )

            bus.register(RegisterIssueCommand, handle_register)
            service = ProcessIssueCommandsService(
                pr_repository=fake_repo,
                comment_reader=fake_reader,
                comment_publisher=fake_publisher,
                issue_command_parser=IssueCommandParser(),
                command_bus=bus,
                logger=FakeLogger(),
            )

            service.execute(self._request(pr_id))

            assert dispatched[0].pr_id.repository == repository
            assert len(fake_publisher.post_calls) == 1
            assert CommentId(value="c1") in fake_repo.save_calls[0].processed_comment_ids

    def test_logs_comment_publish_failure_with_exception_details(
        self,
        _pr_id: PullRequestId,
        _pr_with_review: PullRequest,
        _item: ReviewFinding,
    ) -> None:
        fake_repo = FakePullRequestRepository(_pr_with_review)
        fake_reader = FakeCommentReader(
            [
                PrComment(
                    id=CommentId(value="dismiss-comment"),
                    body=f"dismiss {_item.id}",
                    created_at=datetime(2025, 1, 1, tzinfo=UTC),
                )
            ]
        )
        logger = FakeLogger()
        service = ProcessIssueCommandsService(
            pr_repository=fake_repo,
            comment_reader=fake_reader,
            comment_publisher=FakeCommentPublisher(
                RuntimeError("publisher offline")
            ),
            issue_command_parser=IssueCommandParser(),
            command_bus=InMemoryCommandBus(),
            logger=logger,
        )

        service.execute(self._request(_pr_id))

        assert logger.calls == [
            (
                "err",
                "Failed to publish command response for owner/repo#42: publisher offline",
            )
        ]

    def test_mixed_create_command_with_blocking_id_is_atomic(
        self, _pr_id: PullRequestId, _sha: CommitSha
    ) -> None:
        """A blocking ID prevents creating any issue from the command."""
        suggestion = ReviewFinding(
            id="suggestion-1",
            severity=ItemSeverity.MINOR,
            category=IssueCategory.STYLE,
            file_path="x.py",
            description="Simplify this branch",
        )
        blocking = ReviewFinding(
            id="blocking-1",
            severity=ItemSeverity.CRITICAL,
            category=IssueCategory.BUG,
            file_path="x.py",
            description="Fix this bug",
        )
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="Found issues",
            summary="Review summary",
            model_used="model",
            items=[blocking],
            suggestions=[suggestion],
        )
        pr = PullRequest(id=_pr_id, title="Test PR", head_sha=_sha).add_review(
            review, _sha
        )
        fake_repo = FakePullRequestRepository(pr)
        fake_reader = FakeCommentReader(
            [
                PrComment(
                    id=CommentId(value="create-mixed"),
                    body="create issue suggestion-1, blocking-1",
                    created_at=datetime(2025, 1, 1, tzinfo=UTC),
                )
            ]
        )
        bus = InMemoryCommandBus()
        dispatched: list[RegisterIssueCommand] = []

        def handle_register(command: RegisterIssueCommand) -> Issue:
            dispatched.append(command)
            return Issue(
                id=101,
                repository="owner/repo",
                title="title",
                body="body",
                source_pr_id=_pr_id,
                source_item_id=command.issue_id,
            )

        bus.register(RegisterIssueCommand, handle_register)
        service = ProcessIssueCommandsService(
            pr_repository=fake_repo,
            comment_reader=fake_reader,
            comment_publisher=FakeCommentPublisher(),
            issue_command_parser=IssueCommandParser(),
            command_bus=bus,
            logger=FakeLogger(),
        )

        service.execute(self._request(_pr_id))

        assert dispatched == []
        assert fake_repo.save_calls[0].created_issue_item_ids == frozenset()

    def test_mixed_dismissal_with_blocking_id_is_atomic(
        self, _pr_id: PullRequestId, _sha: CommitSha
    ) -> None:
        """A blocking ID rejects the entire dismissal command."""
        suggestion = ReviewFinding(
            id="suggestion-1",
            severity=ItemSeverity.INFO,
            category=IssueCategory.STYLE,
            file_path="x.py",
            description="Simplify this branch",
        )
        blocking = ReviewFinding(
            id="blocking-1",
            severity=ItemSeverity.MINOR,
            category=IssueCategory.SECURITY,
            file_path="x.py",
            description="Fix this bug",
        )
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="Found issues",
            summary="Review summary",
            model_used="model",
            items=[blocking],
            suggestions=[suggestion],
        )
        pr = PullRequest(id=_pr_id, title="Test PR", head_sha=_sha).add_review(
            review, _sha
        )
        fake_repo = FakePullRequestRepository(pr)
        fake_reader = FakeCommentReader(
            [
                PrComment(
                    id=CommentId(value="dismiss-mixed"),
                    body="dismiss suggestion-1 , blocking-1",
                    created_at=datetime(2025, 1, 1, tzinfo=UTC),
                )
            ]
        )
        fake_publisher = FakeCommentPublisher()
        service = ProcessIssueCommandsService(
            pr_repository=fake_repo,
            comment_reader=fake_reader,
            comment_publisher=fake_publisher,
            issue_command_parser=IssueCommandParser(),
            command_bus=InMemoryCommandBus(),
            logger=FakeLogger(),
        )

        service.execute(self._request(_pr_id))

        saved_pr = fake_repo.save_calls[0]
        assert saved_pr.dismissed_item_ids == frozenset()
        assert saved_pr.latest_review_findings()[1].status is ReviewFindingStatus.CREATED
        assert len(fake_publisher.post_calls) == 1
        assert "blocking-1" in fake_publisher.post_calls[0][1]

    def test_noop_when_no_comments(
        self,
        _pr_id: PullRequestId,
        _sha: CommitSha,
        _pr_with_review: PullRequest,
    ) -> None:
        fake_repo = FakePullRequestRepository(_pr_with_review)
        fake_reader = FakeCommentReader([])
        fake_publisher = FakeCommentPublisher()
        bus = InMemoryCommandBus()
        service = ProcessIssueCommandsService(
            pr_repository=fake_repo,
            comment_reader=fake_reader,
            comment_publisher=fake_publisher,
            issue_command_parser=IssueCommandParser(),
            command_bus=bus,
            logger=FakeLogger(),
        )

        service.execute(self._request(_pr_id))

        assert len(fake_publisher.post_calls) == 0
        assert len(fake_repo.save_calls) == 0

    def test_noop_when_no_review_findings(
        self,
        _pr_id: PullRequestId,
        _sha: CommitSha,
    ) -> None:
        empty_pr = PullRequest(id=_pr_id, title="Test PR", head_sha=_sha)
        fake_repo = FakePullRequestRepository(empty_pr)
        fake_reader = FakeCommentReader([])
        fake_publisher = FakeCommentPublisher()
        bus = InMemoryCommandBus()
        service = ProcessIssueCommandsService(
            pr_repository=fake_repo,
            comment_reader=fake_reader,
            comment_publisher=fake_publisher,
            issue_command_parser=IssueCommandParser(),
            command_bus=bus,
            logger=FakeLogger(),
        )

        service.execute(self._request(_pr_id))

        assert len(fake_reader.get_comments_calls) == 0
        assert len(fake_publisher.post_calls) == 0
        assert len(fake_repo.save_calls) == 0

    def test_persists_partial_issue_creation_before_finalizing_failure(
        self, _pr_id: PullRequestId, _sha: CommitSha,
    ) -> None:
        items = [
            ReviewFinding(
                id="created-first",
                severity=ItemSeverity.MINOR,
                category=IssueCategory.STYLE,
                file_path="x.py",
                description="Simplify this branch",
            ),
            ReviewFinding(
                id="failed-second",
                severity=ItemSeverity.MINOR,
                category=IssueCategory.STYLE,
                file_path="y.py",
                description="Rename this variable",
            ),
        ]
        review = CodeReview(
            items=[],
            verdict=ReviewVerdict.APPROVED,
            reason="No blocking issues",
            summary="Suggestions available",
            model_used="model",
            suggestions=items,
        )
        pr = PullRequest(id=_pr_id, title="Test PR", head_sha=_sha).add_review(
            review, _sha,
        )
        fake_repo = FakePullRequestRepository(pr)
        fake_reader = FakeCommentReader(
            [
                PrComment(
                    id=CommentId(value="create-comment"),
                    body="create issue created-first, failed-second",
                    created_at=datetime(2025, 1, 1, tzinfo=UTC),
                ),
            ],
        )
        fake_publisher = FakeCommentPublisher()
        bus = InMemoryCommandBus()
        dispatched: list[RegisterIssueCommand] = []

        def handle_register(command: RegisterIssueCommand) -> Issue:
            dispatched.append(command)
            if command.issue_id == "failed-second":
                raise IssueCreationError(
                    "owner/repo", 0, "422 validation rejected",
                )
            return Issue(
                id=101,
                repository="owner/repo",
                title="title",
                body="body",
                source_pr_id=_pr_id,
                source_item_id=command.issue_id,
            )

        bus.register(RegisterIssueCommand, handle_register)
        service = ProcessIssueCommandsService(
            pr_repository=fake_repo,
            comment_reader=fake_reader,
            comment_publisher=fake_publisher,
            issue_command_parser=IssueCommandParser(),
            command_bus=bus,
            logger=FakeLogger(),
        )

        service.execute(self._request(_pr_id))
        service.execute(self._request(_pr_id))

        assert [command.issue_id for command in dispatched] == [
            "created-first", "failed-second",
        ]
        saved = fake_repo.save_calls[-1]
        assert saved.created_issue_item_ids == frozenset({"created-first"})
        failure_message = fake_publisher.post_calls[-1][1]
        assert "`failed-second`" in failure_message
        assert "`created-first`" not in failure_message
        assert "Reason: tracker rejected the issue request." in failure_message

    def test_processes_issue_command_and_dispatches_creations(
        self,
        _pr_id: PullRequestId,
        _sha: CommitSha,
        _pr_with_review: PullRequest,
        _item: ReviewFinding,
    ) -> None:
        fake_repo = FakePullRequestRepository(_pr_with_review)
        fake_reader = FakeCommentReader(
            [
                PrComment(
                    id=CommentId(value="c1"),
                    body=f"create issue {_item.id}",
                    created_at=datetime(2025, 1, 1, tzinfo=UTC),
                )
            ]
        )
        fake_publisher = FakeCommentPublisher()
        bus = InMemoryCommandBus()
        created_issue = Issue(
            id=101,
            repository="owner/repo",
            title="[MAJOR] bug: broken",
            body="body",
            source_pr_id=_pr_id,
            source_item_id=_item.id,
        )
        dispatched: list[RegisterIssueCommand] = []

        def handle_register(command: RegisterIssueCommand) -> Issue:
            dispatched.append(command)
            return created_issue

        bus.register(RegisterIssueCommand, handle_register)
        service = ProcessIssueCommandsService(
            pr_repository=fake_repo,
            comment_reader=fake_reader,
            comment_publisher=fake_publisher,
            issue_command_parser=IssueCommandParser(),
            command_bus=bus,
            logger=FakeLogger(),
        )

        response = service.execute(self._request(_pr_id))
        assert response.comments_scanned == 1
        assert fake_reader.get_comments_calls == [_pr_id]

        assert len(dispatched) == 1
        assert dispatched[0].issue_id == _item.id
        assert dispatched[0].pr_id == _pr_id
        assert len(fake_publisher.post_calls) == 1
        assert len(fake_repo.save_calls) == 1
        assert CommentId(value="c1") in fake_repo.save_calls[0].processed_comment_ids
        assert fake_repo.save_calls[0].processed_comment_ids == frozenset(
            {CommentId(value="c1")}
        )

    def test_publishes_invalid_items_message(
        self,
        _pr_id: PullRequestId,
        _sha: CommitSha,
        _pr_with_review: PullRequest,
    ) -> None:
        fake_repo = FakePullRequestRepository(_pr_with_review)
        fake_reader = FakeCommentReader(
            [
                PrComment(
                    id=CommentId(value="c2"),
                    body="create issue invalid-id",
                    created_at=datetime(2025, 1, 1, tzinfo=UTC),
                )
            ]
        )
        fake_publisher = FakeCommentPublisher()
        bus = InMemoryCommandBus()
        service = ProcessIssueCommandsService(
            pr_repository=fake_repo,
            comment_reader=fake_reader,
            comment_publisher=fake_publisher,
            issue_command_parser=IssueCommandParser(),
            command_bus=bus,
            logger=FakeLogger(),
        )

        service.execute(self._request(_pr_id))

        assert len(fake_publisher.post_calls) == 1

    def test_rejection_response_is_not_repeated_after_persistence_failure(
        self, _pr_id: PullRequestId, _sha: CommitSha, _item: ReviewFinding
    ) -> None:
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="Found a blocking issue",
            summary="Review summary",
            model_used="model",
            items=[_item],
        )
        pr = PullRequest(id=_pr_id, title="Test PR", head_sha=_sha).add_review(
            review, _sha
        )
        repository = FailFirstSaveRepository(pr)
        publisher = FakeCommentPublisher()
        reader = FakeCommentReader(
            [
                PrComment(
                    id=CommentId(value="missing-item-command"),
                    body="dismiss missing-item",
                    created_at=datetime(2025, 1, 1, tzinfo=UTC),
                )
            ]
        )
        service = ProcessIssueCommandsService(
            pr_repository=repository,
            comment_reader=reader,
            comment_publisher=publisher,
            issue_command_parser=IssueCommandParser(),
            command_bus=InMemoryCommandBus(),
            logger=FakeLogger(),
        )

        with pytest.raises(RuntimeError, match="temporary persistence failure"):
            service.execute(self._request(_pr_id))
        service.execute(self._request(_pr_id))

        assert len(publisher.post_calls) == 1
        assert "Could not find review items" in publisher.post_calls[0][1]
    def test_raises_when_pr_not_found(
        self, _pr_id: PullRequestId, _sha: CommitSha
    ) -> None:
        fake_repo = FakePullRequestRepository(None)
        service = ProcessIssueCommandsService(
            pr_repository=fake_repo,
            comment_reader=FakeCommentReader([]),
            comment_publisher=FakeCommentPublisher(),
            issue_command_parser=IssueCommandParser(),
            command_bus=InMemoryCommandBus(),
            logger=FakeLogger(),
        )

        with pytest.raises(PullRequestNotFoundError):
            service.execute(self._request(_pr_id))

    def test_skips_already_processed_comment(
        self,
        _pr_id: PullRequestId,
        _sha: CommitSha,
        _pr_with_review: PullRequest,
        _item: ReviewFinding,
    ) -> None:
        processed_pr = _pr_with_review.mark_comment_processed(CommentId(value="c1"))
        fake_repo = FakePullRequestRepository(processed_pr)
        fake_reader = FakeCommentReader(
            [
                PrComment(
                    id=CommentId(value="c1"),
                    body=f"create issue {_item.id}",
                    created_at=datetime(2025, 1, 1, tzinfo=UTC),
                )
            ]
        )
        fake_publisher = FakeCommentPublisher()
        bus = InMemoryCommandBus()
        service = ProcessIssueCommandsService(
            pr_repository=fake_repo,
            comment_reader=fake_reader,
            comment_publisher=fake_publisher,
            issue_command_parser=IssueCommandParser(),
            command_bus=bus,
            logger=FakeLogger(),
        )

        service.execute(self._request(_pr_id))

        assert len(fake_publisher.post_calls) == 0
        assert len(fake_reader.get_comments_calls) == 1

    def test_skips_non_command_comment(
        self,
        _pr_id: PullRequestId,
        _sha: CommitSha,
        _pr_with_review: PullRequest,
    ) -> None:
        fake_repo = FakePullRequestRepository(_pr_with_review)
        fake_reader = FakeCommentReader(
            [
                PrComment(
                    id=CommentId(value="c2"),
                    body="This is a regular discussion comment",
                    created_at=datetime(2025, 1, 1, tzinfo=UTC),
                )
            ]
        )
        fake_publisher = FakeCommentPublisher()
        bus = InMemoryCommandBus()
        service = ProcessIssueCommandsService(
            pr_repository=fake_repo,
            comment_reader=fake_reader,
            comment_publisher=fake_publisher,
            issue_command_parser=IssueCommandParser(),
            command_bus=bus,
            logger=FakeLogger(),
        )

        service.execute(self._request(_pr_id))

        assert len(fake_publisher.post_calls) == 0
