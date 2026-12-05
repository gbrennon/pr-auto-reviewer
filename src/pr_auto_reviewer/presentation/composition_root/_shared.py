"""CompositionRoot — wires all layers and exposes application entry points."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from pr_auto_reviewer.application.dtos.responses.daemon_status_snapshot import (
    DaemonStatusSnapshot,
)
from pr_auto_reviewer.application.ports.inbound.list_allowed_repositories import (
    ListAllowedRepositories,
)
from pr_auto_reviewer.application.ports.inbound.process_issue_commands_port import (
    ProcessIssueCommandsPort,
)
from pr_auto_reviewer.application.ports.inbound.review_pull_request_port import (
    ReviewPullRequestPort,
)
from pr_auto_reviewer.application.ports.outbound.conversation_logger_port import (
    ConversationLoggerPort,
)
from pr_auto_reviewer.application.ports.outbound.notifier_port import NotifierPort
from pr_auto_reviewer.application.ports.outbound.review_reader_port import (
    ReviewReaderPort,
)
from pr_auto_reviewer.application.ports.outbound.token_verifier_port import (
    TokenVerifierPort,
)
from pr_auto_reviewer.application.services.process_issue_commands_service import (
    ProcessIssueCommandsService,
)
from pr_auto_reviewer.application.services.review_pull_request_service import (
    ReviewPullRequestService,
)
from pr_auto_reviewer.domain.services.issue_command_parser import IssueCommandParser
from pr_auto_reviewer.domain.services.review_finding_parser import ReviewFindingParser
from pr_auto_reviewer.infrastructure.client.repo_update_tracker import RepoUpdateTracker
from pr_auto_reviewer.infrastructure.command_bus.in_memory_command_bus import (
    InMemoryCommandBus,
)
from pr_auto_reviewer.infrastructure.config import load_config
from pr_auto_reviewer.infrastructure.container import Container
from pr_auto_reviewer.infrastructure.service_logs import SystemdServiceLogReader
from pr_auto_reviewer.infrastructure.temp_file_cleaner import clean_temp_files
from pr_auto_reviewer.presentation.cli.cli_runner import CliRunner
from pr_auto_reviewer.presentation.polling_daemon import (
    PollingDaemon,
    PollingDaemonConfig,
)
from pr_auto_reviewer.presentation.ports import PrListerPort, RepoListerPort

from .application_components import ApplicationComponents
from .composition_root import CompositionRoot

logger = logging.getLogger(__name__)


def bootstrap(*, notifier: NotifierPort | None = None) -> ApplicationComponents:
    """Backward-compatible entry point.  Delegates to CompositionRoot."""
    try:
        deleted = clean_temp_files()
        if deleted:
            logger.info("Cleaned up %d stale temp file(s) on startup", deleted)
    except Exception:
        logger.warning("Temp file cleanup failed, continuing", exc_info=True)

    root = CompositionRoot(notifier=notifier)
    return root.components


def run_daemon(components: ApplicationComponents | None = None) -> None:
    """Backward-compatible daemon runner."""
    root = CompositionRoot()
    root.run_daemon(components=components)


def status_snapshot() -> DaemonStatusSnapshot:
    """Return structured runtime telemetry from the daemon state store."""
    root = CompositionRoot()
    return root.status_snapshot()


def show_status() -> str:
    """Render human-readable runtime telemetry from the daemon state store."""
    root = CompositionRoot()
    return root.show_status()


def read_service_logs() -> str:
    """Return recent logs from the running reviewer service."""
    return SystemdServiceLogReader("pr-auto-reviewer.service").read()


__all__ = ['CliRunner', 'Container', 'ConversationLoggerPort', 'InMemoryCommandBus', 'IssueCommandParser', 'ListAllowedRepositories', 'NotifierPort', 'PollingDaemon', 'PollingDaemonConfig', 'PrListerPort', 'ProcessIssueCommandsPort', 'ProcessIssueCommandsService', 'RepoListerPort', 'RepoUpdateTracker', 'ReviewFindingParser', 'ReviewPullRequestPort', 'ReviewPullRequestService', 'ReviewReaderPort', 'TokenVerifierPort', 'annotations', 'bootstrap', 'clean_temp_files', 'dataclass', 'load_config', 'logger', 'logging', 'read_service_logs', 'run_daemon', 'show_status', 'status_snapshot']
