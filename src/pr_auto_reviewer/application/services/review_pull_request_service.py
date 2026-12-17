"""Thin inbound facade and dependency bundle for pull-request reviews."""

from __future__ import annotations

from dataclasses import dataclass

from pr_auto_reviewer.application.dtos.requests.review_pull_request_request import (
    ReviewPullRequestRequest,
)
from pr_auto_reviewer.application.dtos.responses.review_pull_request_response import (
    ReviewPullRequestResponse,
)
from pr_auto_reviewer.application.ports.inbound.review_pull_request_port import (
    ReviewPullRequestPort,
)
from pr_auto_reviewer.application.ports.outbound.changeset_fetcher_port import (
    ChangesetFetcherPort,
)
from pr_auto_reviewer.application.ports.outbound.clock_port import ClockPort
from pr_auto_reviewer.application.ports.outbound.command_bus_port import CommandBusPort
from pr_auto_reviewer.application.ports.outbound.conversation_logger_port import (
    ConversationLoggerPort,
)
from pr_auto_reviewer.application.ports.outbound.daemon_runtime_state_port import (
    DaemonRuntimeStatePort,
)
from pr_auto_reviewer.application.ports.outbound.llm_review_port import LlmReviewPort
from pr_auto_reviewer.application.ports.outbound.pull_request_repository_port import (
    PullRequestRepositoryPort,
)
from pr_auto_reviewer.application.ports.outbound.review_context_factory_port import (
    ReviewContextFactoryPort,
)
from pr_auto_reviewer.application.ports.outbound.review_publisher_port import (
    ReviewPublisherPort,
)
from pr_auto_reviewer.application.ports.outbound.token_verifier_port import (
    TokenVerifierPort,
)
from pr_auto_reviewer.domain.messages.commands.review_pull_request_command import (
    ReviewPullRequestCommand,
)
from pr_auto_reviewer.domain.ports.logger_port import LoggerPort
from pr_auto_reviewer.domain.value_objects.commit_sha import CommitSha
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId
from pr_auto_reviewer.domain.value_objects.review_plan import ReviewPlan


@dataclass(frozen=True)
class ReviewPullRequestDependencies:
    """Collect ports and optional collaborators used by a review run."""

    pr_repository: PullRequestRepositoryPort
    changeset_fetcher: ChangesetFetcherPort
    review_context_factory: ReviewContextFactoryPort
    llm_review: LlmReviewPort
    review_publisher: ReviewPublisherPort
    logger: LoggerPort
    token_verifier: TokenVerifierPort | None = None
    command_bus: CommandBusPort | None = None
    conversation_logger: ConversationLoggerPort | None = None
    plan: ReviewPlan | None = None
    checkpoint_port: DaemonRuntimeStatePort | None = None
    clock: ClockPort | None = None


class ReviewPullRequestService(ReviewPullRequestPort):
    """Delegate the inbound review request to the execution coordinator."""

    def __init__(self, dependencies: ReviewPullRequestDependencies) -> None:
        from .review_execution import ReviewExecution

        self._execution = ReviewExecution(dependencies)

    def execute(self, request: ReviewPullRequestRequest) -> ReviewPullRequestResponse:
        """Execute one review request through the configured ports."""
        command = ReviewPullRequestCommand(
            pr_id=PullRequestId(
                repository=request.repository,
                number=request.pull_request_number,
            ),
            head_sha=CommitSha(value=request.head_sha),
            title=request.title,
            description=request.description,
            review_requested=request.review_requested,
            force=request.force,
            target_branch=request.target_branch,
            review_request_event_id=request.review_request_event_id,
            latest_review_id=request.latest_review_id,
            latest_review_dismissed=request.latest_review_dismissed,
            execution_control=request.execution_control,
        )
        result = self._execution.run(command)
        return ReviewPullRequestResponse(
            reviewed=result.reviewed,
            duration_seconds=result.duration_seconds,
            pause=result.pause,
        )
