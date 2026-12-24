import logging
from pathlib import Path

from pr_auto_reviewer.application.dtos.requests.show_status_request import (
    ShowStatusRequest,
)
from pr_auto_reviewer.application.dtos.responses.daemon_status_snapshot import (
    DaemonStatusSnapshot,
)
from pr_auto_reviewer.application.ports.outbound.git_credential_provider_port import (
    GitCredentialProviderPort,
)
from pr_auto_reviewer.application.services.daemon_runtime_state_event_handler import (
    DaemonRuntimeStateEventHandler,
)
from pr_auto_reviewer.application.services.issue_content_preparation_service import (
    IssueContentPreparationService,
)
from pr_auto_reviewer.application.services.list_allowed_repositories_service import (
    ListAllowedRepositoriesService,
)
from pr_auto_reviewer.application.services.register_issue_service import (
    RegisterIssueService,
)
from pr_auto_reviewer.application.services.review_execution_control_service import (
    ReviewExecutionControlService,
)
from pr_auto_reviewer.application.services.review_pull_request_service import (
    ReviewPullRequestDependencies,
    ReviewPullRequestService,
)
from pr_auto_reviewer.application.services.review_timing_controller import (
    ReviewTimingController,
)
from pr_auto_reviewer.application.services.show_status_service import (
    ShowStatusService,
)
from pr_auto_reviewer.domain.messages.commands.register_issue_command import (
    RegisterIssueCommand,
)
from pr_auto_reviewer.domain.messages.events.phase_completed_event import (
    PhaseCompletedEvent,
)
from pr_auto_reviewer.domain.messages.events.review_phase_started_event import (
    ReviewPhaseStartedEvent,
)
from pr_auto_reviewer.domain.messages.events.review_turn_parsed_event import (
    ReviewTurnParsedEvent,
)
from pr_auto_reviewer.domain.services.repository_allow_list import (
    RepositoryAllowList,
)
from pr_auto_reviewer.domain.value_objects.clone_protocol import CloneProtocol
from pr_auto_reviewer.domain.value_objects.review_time_policy import ReviewTimePolicy
from pr_auto_reviewer.infrastructure.client.api_access_capability_state import (
    ApiAccessCapabilityState,
)
from pr_auto_reviewer.infrastructure.client.api_access_capability_store import (
    ApiAccessCapabilityStore,
)
from pr_auto_reviewer.infrastructure.clock.utc_clock import UtcClock
from pr_auto_reviewer.infrastructure.command_bus.register_issue_command_adapter import (
    RegisterIssueCommandAdapter,
)
from pr_auto_reviewer.infrastructure.config.app_paths import AppPaths
from pr_auto_reviewer.infrastructure.config.config import ConfigLoader
from pr_auto_reviewer.infrastructure.config.repository_allow_list_entries import (
    ConfiguredRepositoryAllowListEntries,
)
from pr_auto_reviewer.infrastructure.config.sha_config_reloader import (
    ShaConfigReloader,
)
from pr_auto_reviewer.infrastructure.container.conversation_prompt_renderer_adapter import (
    ConversationPromptRendererAdapter,
)
from pr_auto_reviewer.infrastructure.git_credentials import (
    InteractiveGitCredentialPrompter,
)
from pr_auto_reviewer.infrastructure.git_platform.git_provider import GitProvider
from pr_auto_reviewer.infrastructure.persistence.json_daemon_runtime_state_store import (
    JsonDaemonRuntimeStateStore,
)
from pr_auto_reviewer.infrastructure.process_liveness import SystemProcessLiveness
from pr_auto_reviewer.infrastructure.python_logger_adapter import NOTICE_LEVEL
from pr_auto_reviewer.presentation.tui.status_snapshot_mapper import (
    StatusSnapshotMapper,
)
from pr_auto_reviewer.presentation.tui.status_text_formatter import StatusTextFormatter

from ._shared import (
    CliRunner,
    Container,
    IssueCommandParser,
    NotifierPort,
    PollingDaemon,
    PollingDaemonConfig,
    ProcessIssueCommandsService,
    RepoUpdateTracker,
    ReviewFindingParser,
    load_config,
)
from .application_components import ApplicationComponents

logger = logging.getLogger(__name__)


class CompositionRoot:
    """Wires infrastructure, application and presentation layers.

    Creates the DI container, builds application services, and exposes
    fully-wired presentation-layer entry points.
    """

    def __init__(
        self,
        config_path: str | None = None,
        *,
        notifier: NotifierPort | None = None,
        credential_provider: GitCredentialProviderPort | None = None,
    ) -> None:
        _ = config_path
        config = load_config()
        self._setup_logging(config.debug)
        self._notifier_override = notifier
        self._credential_provider = credential_provider
        self._runtime_state = JsonDaemonRuntimeStateStore(
            AppPaths.state_dir() / "daemon-status.json"
        )
        self._clock = UtcClock()
        self._review_time_policy = ReviewTimePolicy(
            poll_interval_seconds=config.poll_interval,
            threshold_seconds=config.review_max_duration_seconds,
        )
        self._execution_control_service = ReviewExecutionControlService(
            self._runtime_state,
            self._clock,
            self._review_time_policy,
        )
        self._timing_controller = ReviewTimingController(
            self._clock,
            self._review_time_policy,
        )
        self._container = Container(
            config,
            timing_controller=self._timing_controller,
            execution_control_service=self._execution_control_service,
        )
        self._components = self._wire_components()

    @property
    def components(self) -> ApplicationComponents:
        return self._components

    @property
    def container(self) -> Container:
        return self._container

    def run_daemon(
        self, components: ApplicationComponents | None = None,
    ) -> None:
        config = self.container.config
        active = components or self._components

        daemon_config = PollingDaemonConfig(
            poll_interval_seconds=config.poll_interval,
            review_max_duration_seconds=config.review_max_duration_seconds,
            repos_filter=config.repos_filter or None,
            repos_allow_list=config.repos_allow_list,
            platforms=self._polling_platforms(config.platform_mode),
            run_once=config.run_once,
            force_pr=config.force_pr,
        )

        runtime_state = self._runtime_state

        user_cfg_path = Path(AppPaths.config_dir() / "config")
        config_reloader = ShaConfigReloader(user_cfg_path, ConfigLoader())

        event_handler = DaemonRuntimeStateEventHandler(runtime_state)
        self.container.event_bus.subscribe(
            ReviewPhaseStartedEvent, event_handler.handle_phase_started
        )
        self.container.event_bus.subscribe(
            PhaseCompletedEvent, event_handler.handle_phase_completed
        )
        self.container.command_bus.register(
            ReviewTurnParsedEvent, event_handler.handle_turn_parsed
        )

        daemon = PollingDaemon(
            config=daemon_config,
            repo_lister=active.repo_lister,
            pr_lister=active.pr_lister,
            review_service=active.review_service,
            notifier=active.notifier,
            update_tracker=RepoUpdateTracker(),
            repository_allow_list=RepositoryAllowList.from_entries(
                config.repos_allow_list
            ),
            process_commands_service=active.process_commands_service,
            pr_repository=self.container.pr_repository,
            runtime_state=runtime_state,
            config_reloader=config_reloader,
            command_failure_backoff=self.container.remote_host_backoff,
            execution_control_service=self._execution_control_service,
        )

        self._authenticate_for_git_host(config)
        daemon.start()

    def status_snapshot(self) -> DaemonStatusSnapshot:
        """Return structured runtime telemetry from the daemon status store."""
        response = self._status_service().execute(ShowStatusRequest())
        return StatusSnapshotMapper().from_payload(response.snapshot)

    def show_status(self) -> str:
        """Render runtime telemetry as presentation-layer text."""
        return StatusTextFormatter().format(self.status_snapshot())


    def _status_service(self) -> ShowStatusService:
        state_path = AppPaths.state_dir() / "daemon-status.json"
        runtime_state = JsonDaemonRuntimeStateStore(state_path)
        config = self.container.config
        capability_state = ApiAccessCapabilityState(
            ApiAccessCapabilityStore(AppPaths.state_dir() / "api-capabilities.json")
        )
        return ShowStatusService(
            runtime_state=runtime_state,
            process_liveness=SystemProcessLiveness(),
            allowed_repositories=config.repos_allow_list,
            poll_interval_seconds=config.poll_interval,
            capability_query=capability_state,
        )

    def _setup_logging(self, debug: bool) -> None:
        log_level = logging.DEBUG if debug else NOTICE_LEVEL
        logging.basicConfig(
            level=log_level,
            format="%(asctime)s %(levelname)s %(name)s %(message)s",
            force=True,
        )
        logging.getLogger("pr_auto_reviewer").setLevel(log_level)
        logging.getLogger("urllib3").setLevel(logging.WARNING)
        logging.getLogger("requests").setLevel(logging.WARNING)

    def _polling_platforms(self, platform_mode: GitProvider) -> tuple[str, ...]:
        """Return platform prefixes used for allow-list candidate expansion."""
        if platform_mode == GitProvider.BOTH:
            return ("github", "forgejo")
        if platform_mode == GitProvider.GITHUB:
            return ("github",)
        return ("forgejo",)

    def _git_host(self, config) -> str:
        if config.platform_mode == GitProvider.GITHUB:
            return "github.com"
        return "codeberg.org"

    def _authenticate_for_git_host(self, config) -> None:
        if config.clone_protocol == CloneProtocol.SSH:
            return
        provider = self._credential_provider
        if provider is None:
            provider = InteractiveGitCredentialPrompter()
        protocol = config.clone_protocol.value
        host = self._git_host(config)
        credentials = provider.prompt(protocol, host)
        if credentials is None:
            logger.warning(
                "No git credentials provided for %s over %s; "
                "clones may fail with authentication errors.",
                host, protocol,
            )
            return
        self.container.local_repository.credentials = credentials

    def _wire_issue_services(self) -> ProcessIssueCommandsService:
        c = self.container
        issue_content_preparation = IssueContentPreparationService(
            chat_port=c.chat_client,
            prompt_renderer=ConversationPromptRendererAdapter(),
            logger=c.logger_port,
        )
        register_svc = RegisterIssueService(
            pr_repository=c.pr_repository,
            issue_content_preparer=issue_content_preparation,
            issue_tracker=c.issue_tracker,
            logger=c.logger_port,
        )
        c.command_bus.register(
            RegisterIssueCommand,
            RegisterIssueCommandAdapter(register_svc).execute,
        )
        return ProcessIssueCommandsService(
            pr_repository=c.pr_repository,
            comment_reader=c.comment_reader,
            comment_publisher=c.comment_publisher,
            issue_command_parser=IssueCommandParser(),
            command_bus=c.command_bus,
            logger=c.logger_port,
        )

    def _wire_components(self) -> ApplicationComponents:
        c = self.container
        notifier = (
            self._notifier_override
            if self._notifier_override is not None
            else c.notifier
        )
        review_service = ReviewPullRequestService(
            ReviewPullRequestDependencies(
                pr_repository=c.pr_repository,
                changeset_fetcher=c.changeset_fetcher,
                review_context_factory=c.review_context_factory,
                llm_review=c.llm_review,
                review_publisher=c.review_publisher,
                logger=c.logger_port,
                token_verifier=c.token_verifier,
                command_bus=c.command_bus,
                conversation_logger=c.conversation_logger,
                plan=c.review_plan,
            )
        )
        process_commands_service = self._wire_issue_services()
        item_parser = ReviewFindingParser()
        list_allowed_repos = ListAllowedRepositoriesService(
            ConfiguredRepositoryAllowListEntries(c.config.repos_allow_list)
        )
        cli_runner = CliRunner(
            review_service=review_service,
            process_commands_service=process_commands_service,
            review_reader=c.review_reader,
            pr_lister=c.pr_lister,
            review_finding_parser=item_parser,
            pr_repository=c.pr_repository,
            notifier=notifier,
            token_verifier=c.token_verifier,
            output_mode=c.config.output_mode,
            list_allowed_repositories=list_allowed_repos,
            execution_control_service=self._execution_control_service,
            current_cycle=0,
        )
        return ApplicationComponents(
            review_service=review_service,
            process_commands_service=process_commands_service,
            review_reader=c.review_reader,
            pr_lister=c.pr_lister,
            repo_lister=c.repo_lister,
            review_finding_parser=item_parser,
            cli_runner=cli_runner,
            list_allowed_repositories=list_allowed_repos,
            notifier=notifier,
            token_verifier=c.token_verifier,
        )

