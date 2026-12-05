"""ProcessIssueCommandsService — scans PR comments for review commands."""

from __future__ import annotations

from collections.abc import Sequence
from typing import cast

from pr_auto_reviewer.application.dtos.requests.process_issue_commands_request import (
    ProcessIssueCommandsRequest,
)
from pr_auto_reviewer.application.dtos.responses.process_issue_commands_response import (
    ProcessIssueCommandsResponse,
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
from pr_auto_reviewer.domain.messages.messages import (
    dismissed_items_message,
    invalid_items_message,
    issue_creation_failed_message,
    issues_created_message,
    rejected_command_items_message,
)
from pr_auto_reviewer.domain.ports.logger_port import LoggerPort
from pr_auto_reviewer.domain.services.issue_command_parser import (
    IssueCommandParser,
)
from pr_auto_reviewer.domain.value_objects.issue_command import IssueCommand
from pr_auto_reviewer.domain.value_objects.issue_command_action import (
    IssueCommandAction,
)
from pr_auto_reviewer.domain.value_objects.pr_comment import PrComment
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId

from ..ports.inbound.process_issue_commands_port import (
    ProcessIssueCommandsPort,
)
from ..ports.outbound.command_bus_port import CommandBusPort
from ..ports.outbound.comment_publisher_port import CommentPublisherPort
from ..ports.outbound.comment_reader_port import CommentReaderPort
from ..ports.outbound.pull_request_repository_port import (
    PullRequestRepositoryPort,
)


class ProcessIssueCommandsService(ProcessIssueCommandsPort):
    """Processes issue commands from PR comments by verifying and dispatching."""

    _DEPENDENCY_NAMES = (
        "pr_repository",
        "comment_reader",
        "comment_publisher",
        "issue_command_parser",
        "command_bus",
        "logger",
    )
    _FAILURE_RULES = (
        (("401", "unauthorized", "token"), "tracker authentication failed"),
        (("403", "forbidden"), "tracker authorization failed"),
        (("429", "rate limit"), "tracker rate limit reached"),
        (("timeout", "connection"), "tracker transport unavailable"),
    )

    def __init__(
        self,
        *dependencies: object,
        **named_dependencies: object,
    ) -> None:
        values = self._dependency_values(dependencies, named_dependencies)
        self._pr_repository = cast(
            PullRequestRepositoryPort, values["pr_repository"],
        )
        self._comment_reader = cast(
            CommentReaderPort, values["comment_reader"],
        )
        self._comment_publisher = cast(
            CommentPublisherPort, values["comment_publisher"],
        )
        self._issue_command_parser = cast(
            IssueCommandParser, values["issue_command_parser"],
        )
        self._command_bus = cast(CommandBusPort, values["command_bus"])
        self._logger = cast(LoggerPort, values["logger"])

    def execute(
        self, request: ProcessIssueCommandsRequest,
    ) -> ProcessIssueCommandsResponse:
        """Scan comments for issue commands and return the scan count."""
        pr_id = PullRequestId(
            repository=request.repository,
            number=request.pull_request_number,
        )
        pr = self._load_pull_request(pr_id)
        return ProcessIssueCommandsResponse(
            comments_scanned=self._process_comments_for_pull_request(pr)
        )

    def _dependency_values(
        self,
        positional: tuple[object, ...],
        named: dict[str, object],
    ) -> dict[str, object]:
        if positional:
            if named or len(positional) != len(self._DEPENDENCY_NAMES):
                raise TypeError("expected six process-issue dependencies")
            return dict(zip(self._DEPENDENCY_NAMES, positional))
        return named

    def _load_pull_request(self, pr_id: PullRequestId) -> PullRequest:
        pr = self._pr_repository.find(pr_id)
        if pr is None:
            raise PullRequestNotFoundError(f"PullRequest {pr_id} not found")
        return pr

    def _fetch_comments(self, pr: PullRequest) -> list[PrComment]:
        return self._comment_reader.get_comments(pr.id)

    def _partition_item_ids(
        self, requested: Sequence[str], items: Sequence[ReviewFinding],
    ) -> tuple[list[str], list[str], list[str]]:
        items_by_id = {item.id: item for item in items}
        buckets: dict[str, list[str]] = {
            "valid": [],
            "rejected": [],
            "unknown": [],
        }
        for item_id in requested:
            bucket = self._item_id_bucket(items_by_id.get(item_id))
            buckets[bucket].append(item_id)
        return buckets["valid"], buckets["rejected"], buckets["unknown"]

    def _item_id_bucket(self, item: ReviewFinding | None) -> str:
        if item is None:
            return "unknown"
        if item.is_open and not item.is_blocking:
            return "valid"
        return "rejected"

    def _publish_comment(self, pr: PullRequest, body: str) -> None:
        try:
            self._comment_publisher.post(pr.id, body)
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            self._logger.err(
                f"Failed to publish command response for {pr.id}: {error}"
            )

    def _publish_invalid_items_message(
        self,
        pr: PullRequest,
        invalid: list[str],
        review_findings: Sequence[ReviewFinding],
    ) -> None:
        self._publish_comment(
            pr, invalid_items_message(invalid, list(review_findings)),
        )

    def _publish_rejected_items_message(
        self,
        pr: PullRequest,
        rejected: list[str],
        action: IssueCommandAction,
        review_findings: Sequence[ReviewFinding],
    ) -> None:
        self._publish_comment(
            pr, rejected_command_items_message(action, rejected, review_findings),
        )

    def _dispatch_issue_creations(
        self, pr: PullRequest, valid: list[str],
    ) -> tuple[list[Issue], list[str], list[str]]:
        created: list[Issue] = []
        failed: list[str] = []
        failure_reasons: list[str] = []
        for issue_id in valid:
            command = RegisterIssueCommand(pr_id=pr.id, issue_id=issue_id)
            try:
                result = self._command_bus.dispatch(command)
            except IssueCreationError as error:
                failed.append(issue_id)
                failure_reasons.append(
                    self._classify_issue_creation_failure(error),
                )
                continue
            if isinstance(result, Issue):
                created.append(result)
            else:
                failed.append(issue_id)
                failure_reasons.append("tracker returned no issue")
        return created, failed, failure_reasons

    def _classify_issue_creation_failure(self, error: IssueCreationError) -> str:
        reason = error.reason.casefold()
        for markers, message in self._FAILURE_RULES:
            if self._contains_marker(reason, markers):
                return message
        if self._contains_status(reason):
            return "tracker rejected the issue request"
        return "tracker issue creation failed"

    def _contains_marker(self, reason: str, markers: tuple[str, ...]) -> bool:
        return any(marker in reason for marker in markers)

    def _contains_status(self, reason: str) -> bool:
        return any(str(status) in reason for status in (400, 404, 409, 422))

    def _publish_issues_created_message(
        self,
        pr: PullRequest,
        created_issues: list[Issue],
        review_findings: Sequence[ReviewFinding],
    ) -> None:
        self._publish_comment(
            pr, issues_created_message(created_issues, review_findings),
        )

    def _publish_dismissed_items_message(
        self,
        pr: PullRequest,
        dismissed: list[str],
        review_findings: Sequence[ReviewFinding],
    ) -> None:
        self._publish_comment(
            pr, dismissed_items_message(dismissed, review_findings),
        )

    def _process_each_comment(
        self,
        pr: PullRequest,
        comments: list[PrComment],
    ) -> PullRequest:
        for comment in comments:
            updated_pr, persisted = self._handle_single_comment(
                pr, comment, pr.latest_review_findings(),
            )
            if updated_pr != pr and not persisted:
                self._persist_pull_request(updated_pr)
            pr = updated_pr
        return pr

    def _handle_single_comment(
        self,
        pr: PullRequest,
        comment: PrComment,
        review_findings: Sequence[ReviewFinding],
    ) -> tuple[PullRequest, bool]:
        if pr.is_comment_processed(comment.id):
            return pr, False
        command = self._issue_command_parser.parse(
            comment.id.value, comment.body,
        )
        if command is None:
            return pr, False
        return self._apply_command(pr, command, review_findings, comment)

    def _apply_command(
        self,
        pr: PullRequest,
        command: IssueCommand,
        review_findings: Sequence[ReviewFinding],
        comment: PrComment,
    ) -> tuple[PullRequest, bool]:
        partition = self._partition_item_ids(
            command.item_ids, review_findings,
        )
        if partition[1] or partition[2]:
            claimed = self._pr_repository.claim_comment(
                pr.id, comment.id,
            )
            if claimed is None:
                return pr, False
            self._publish_rejections(
                claimed, partition, command.action, review_findings,
            )
            return claimed, True
        updated_pr = pr.mark_comment_processed(comment.id)
        return self._apply_valid_command(
            updated_pr, partition[0], command.action, review_findings,
        ), False

    def _publish_rejections(
        self,
        pr: PullRequest,
        partition: Sequence[Sequence[str]],
        action: IssueCommandAction,
        review_findings: Sequence[ReviewFinding],
    ) -> None:
        _, rejected, unknown = partition
        if unknown:
            self._publish_invalid_items_message(
                pr, list(unknown), review_findings,
            )
        if rejected:
            self._publish_rejected_items_message(
                pr, list(rejected), action, review_findings,
            )

    def _apply_valid_command(
        self,
        pr: PullRequest,
        valid: list[str],
        action: IssueCommandAction,
        review_findings: Sequence[ReviewFinding],
    ) -> PullRequest:
        if action is IssueCommandAction.DISMISS:
            return self._dismiss_items(pr, valid, review_findings)
        return self._create_issues(pr, valid, review_findings)

    def _dismiss_items(
        self,
        pr: PullRequest,
        valid: list[str],
        review_findings: Sequence[ReviewFinding],
    ) -> PullRequest:
        updated_pr = pr.dismiss_findings(*valid)
        if valid:
            self._publish_dismissed_items_message(
                updated_pr, valid, review_findings,
            )
        return updated_pr

    def _available_issue_ids(
        self, pr: PullRequest, valid: list[str],
    ) -> list[str]:
        return list(
            dict.fromkeys(
                item_id
                for item_id in valid
                if item_id not in pr.created_issue_item_ids
            )
        )

    def _publish_creation_outcomes(
        self,
        pr: PullRequest,
        outcome: tuple[list[Issue], list[str], list[str]],
        review_findings: Sequence[ReviewFinding],
    ) -> None:
        created_issues, failed_ids, failure_reasons = outcome
        if created_issues:
            self._publish_issues_created_message(
                pr, created_issues, review_findings,
            )
        if failed_ids:
            reason = "; ".join(dict.fromkeys(failure_reasons))
            self._publish_comment(
                pr,
                issue_creation_failed_message(
                    failed_ids, review_findings, reason=reason,
                ),
            )


    def _create_issues(
        self,
        pr: PullRequest,
        valid: list[str],
        review_findings: Sequence[ReviewFinding],
    ) -> PullRequest:
        available_ids = self._available_issue_ids(pr, valid)
        outcome = self._dispatch_issue_creations(pr, available_ids)
        updated_pr = pr.record_created_issue_items(
            *(issue.source_item_id for issue in outcome[0]),
        )
        self._publish_creation_outcomes(updated_pr, outcome, review_findings)
        return updated_pr

    def _persist_pull_request(self, pr: PullRequest) -> None:
        self._pr_repository.save(pr)

    def _process_comments_for_pull_request(self, pr: PullRequest) -> int:
        items = pr.latest_review_findings()
        if not items:
            return 0

        comments = self._fetch_comments(pr)
        if not comments:
            return 0

        self._process_each_comment(pr, comments)
        return len(comments)





