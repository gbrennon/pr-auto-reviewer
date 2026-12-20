"""Container — DI container that owns all infrastructure-layer objects."""

from __future__ import annotations

import logging
from pathlib import Path

from pr_auto_reviewer.application.ports.outbound.agent_chat_port import (
    AgentChatPort,
)
from pr_auto_reviewer.application.ports.outbound.changeset_fetcher_port import (
    ChangesetFetcherPort,
)
from pr_auto_reviewer.application.ports.outbound.command_bus_port import (
    CommandBusPort,
)
from pr_auto_reviewer.application.ports.outbound.comment_publisher_port import (
    CommentPublisherPort,
)
from pr_auto_reviewer.application.ports.outbound.comment_reader_port import (
    CommentReaderPort,
)
from pr_auto_reviewer.application.ports.outbound.event_bus_port import EventBusPort
from pr_auto_reviewer.application.ports.outbound.fragment_repository_port import (
    FragmentRepositoryPort,
)
from pr_auto_reviewer.application.ports.outbound.issue_tracker_port import (
    IssueTrackerPort,
)
from pr_auto_reviewer.application.ports.outbound.llm_review_port import (
    LlmReviewPort,
)
from pr_auto_reviewer.application.ports.outbound.notifier_port import (
    NotifierPort,
)
from pr_auto_reviewer.application.ports.outbound.prompt_renderer_port import (
    PromptRendererPort,
)
from pr_auto_reviewer.application.ports.outbound.pull_request_repository_port import (
    PullRequestRepositoryPort,
)
from pr_auto_reviewer.application.ports.outbound.repository_context_port import (
    RepositoryContextPort,
)
from pr_auto_reviewer.application.ports.outbound.review_context_factory_port import (
    ReviewContextFactoryPort,
)
from pr_auto_reviewer.application.ports.outbound.review_publisher_port import (
    ReviewPublisherPort,
)
from pr_auto_reviewer.application.ports.outbound.review_reader_port import (
    ReviewReaderPort,
)
from pr_auto_reviewer.application.ports.outbound.token_verifier_port import (
    TokenVerifierPort,
)
from pr_auto_reviewer.application.services.review_execution_control_service import (
    ReviewExecutionControlService,
)
from pr_auto_reviewer.application.services.review_timing_controller import (
    ReviewTimingController,
)
from pr_auto_reviewer.domain.ports.logger_port import LoggerPort
from pr_auto_reviewer.domain.value_objects.review_plan import ReviewPlan
from pr_auto_reviewer.infrastructure.client.git_platform_http_client import (
    GitPlatformHttpClient,
)
from pr_auto_reviewer.infrastructure.client.remote_host_backoff import (
    RemoteHostBackoff,
)
from pr_auto_reviewer.infrastructure.config import Config, load_config
from pr_auto_reviewer.infrastructure.container._core_services import wire_core_services
from pr_auto_reviewer.infrastructure.container._platform_clients import (
    wire_platform_clients,
)
from pr_auto_reviewer.infrastructure.container.platform_adapters import (
    wire_platform_adapters,
)
from pr_auto_reviewer.infrastructure.conversation_logger import (
    MarkdownConversationLogger,
)
from pr_auto_reviewer.infrastructure.local_repository.local_git_repository import (
    LocalGitRepository,
)
from pr_auto_reviewer.infrastructure.persistence.null_pull_request_repository import (
    NullPullRequestRepository,
)
from pr_auto_reviewer.presentation.ports import PrListerPort, RepoListerPort

logger = logging.getLogger(__name__)


class Container:
    """Dependency-injection container.  Creates and wires all infrastructure
    adapters based on Config."""

    def __init__(
        self,
        config: Config | None = None,
        *,
        timing_controller: ReviewTimingController | None = None,
        execution_control_service: ReviewExecutionControlService | None = None,
    ) -> None:
        self._config = config or load_config()
        self._timing_controller = timing_controller
        self._execution_control_service = execution_control_service
        self._pr_repository: PullRequestRepositoryPort = NullPullRequestRepository()
        self._wire()

    @property
    def config(self) -> Config:
        return self._config

    @property
    def http_client(self) -> GitPlatformHttpClient:
        return self._http_client

    @property
    def reviewer_client(self) -> GitPlatformHttpClient:
        return self._reviewer_client

    @property
    def pr_repository(self) -> PullRequestRepositoryPort:
        return self._pr_repository

    @property
    def changeset_fetcher(self) -> ChangesetFetcherPort:
        return self._changeset_fetcher

    @property
    def repository_context(self) -> RepositoryContextPort:
        return self._repository_context

    @property
    def llm_review(self) -> LlmReviewPort:
        return self._llm_review

    @property
    def review_publisher(self) -> ReviewPublisherPort:
        return self._review_publisher

    @property
    def conversation_logger(self) -> MarkdownConversationLogger:
        return self._conversation_logger

    @property
    def logger_port(self) -> LoggerPort:
        return self._logger_port

    @property
    def review_reader(self) -> ReviewReaderPort:
        return self._review_reader

    @property
    def comment_reader(self) -> CommentReaderPort:
        return self._comment_reader

    @property
    def comment_publisher(self) -> CommentPublisherPort:
        return self._comment_publisher

    @property
    def issue_tracker(self) -> IssueTrackerPort:
        return self._issue_tracker

    @property
    def chat_client(self) -> AgentChatPort:
        return self._chat_client

    @property
    def command_bus(self) -> CommandBusPort:
        return self._command_bus
    @property
    def event_bus(self) -> EventBusPort:
        return self._event_bus

    @property
    def repo_lister(self) -> RepoListerPort:
        return self._repo_lister

    @property
    def pr_lister(self) -> PrListerPort:
        return self._pr_lister

    @property
    def review_context_factory(self) -> ReviewContextFactoryPort:
        return self._review_context_factory

    @property
    def fragment_repository(self) -> FragmentRepositoryPort:
        return self._fragment_repository

    @property
    def notifier(self) -> NotifierPort:
        return self._notifier

    @property
    def token_verifier(self) -> TokenVerifierPort:
        return self._token_verifier

    @property
    def remote_host_backoff(self) -> RemoteHostBackoff:
        return self._remote_host_backoff

    @property
    def fragment_renderer(self) -> PromptRendererPort:
        return self._fragment_renderer

    @property
    def fragment_max_tokens(self) -> int | None:
        return self._fragment_max_tokens

    @property
    def review_plan(self) -> ReviewPlan:
        return self._review_plan

    @property
    def local_repository(self) -> LocalGitRepository:
        return self._local_repository

    
    def _wire(self) -> None:
        is_terminal = self._config.output_mode == "terminal"
        self._remote_host_backoff = RemoteHostBackoff(
            threshold=self._config.remote_failure_threshold,
            interval_seconds=self._config.remote_failure_interval_seconds,
            interval_increment_seconds=(
                self._config.remote_failure_interval_increment_seconds
            ),
            quarantine_seconds=self._config.remote_failure_quarantine_seconds,
        )
        clients = wire_platform_clients(
            self._config,
            remote_host_backoff=self._remote_host_backoff,
        )
        self._http_client = clients.http_client
        self._reviewer_client = clients.reviewer_client
        self._token_verifier = clients.token_verifier

        self._local_repository = LocalGitRepository(
            Path(self._config.local_clone_base_dir),
            remote_host_backoff=self._remote_host_backoff,
        )
        local_repository = self._local_repository
        adapters = wire_platform_adapters(
            self._config, clients, is_terminal, local_repository=local_repository
        )
        self._repository_context = adapters.repository_context
        self._changeset_fetcher = adapters.changeset_fetcher
        self._review_publisher = adapters.review_publisher
        self._review_reader = adapters.review_reader
        self._comment_reader = adapters.comment_reader
        self._comment_publisher = adapters.comment_publisher
        self._issue_tracker = adapters.issue_tracker
        self._repo_lister = adapters.repo_lister
        self._pr_lister = adapters.pr_lister

        core = wire_core_services(
            self._config,
            self._repository_context,
            timing_controller=self._timing_controller,
            execution_control_service=self._execution_control_service,
        )
        self._pr_repository = core.pr_repository
        self._llm_review = core.llm_review
        self._command_bus = core.command_bus
        self._event_bus = core.event_bus
        self._conversation_logger = core.conversation_logger
        self._logger_port = core.logger_port
        self._notifier = core.notifier
        self._fragment_repository = core.fragment_repository
        self._fragment_renderer = core.fragment_renderer
        self._fragment_max_tokens = core.fragment_max_tokens
        self._review_context_factory = core.review_context_factory
        self._review_plan = core.review_plan
        self._chat_client = core.chat_client
