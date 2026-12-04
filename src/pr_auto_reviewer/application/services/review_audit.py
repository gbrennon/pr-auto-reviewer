"""Historical remediation audit preparation."""

from __future__ import annotations

from datetime import UTC, datetime

from pr_auto_reviewer.application.ports.outbound.command_bus_port import CommandBusPort
from pr_auto_reviewer.domain.entities.pull_request import PullRequest
from pr_auto_reviewer.domain.messages.commands.audit_remediation_command import (
    AuditRemediationCommand,
)
from pr_auto_reviewer.domain.services.review_history_policy import ReviewHistoryPolicy
from pr_auto_reviewer.domain.value_objects.pull_request_diff import PullRequestDiff
from pr_auto_reviewer.domain.value_objects.review_audit_result import ReviewAuditResult


class ReviewAudit:
    """Run historical remediation auditing through the optional command bus."""

    def __init__(
        self, command_bus: CommandBusPort | None, history_policy: ReviewHistoryPolicy
    ) -> None:
        self._command_bus = command_bus
        self._history_policy = history_policy

    def audit(self, pr: PullRequest, diff: PullRequestDiff) -> ReviewAuditResult:
        """Return a complete audit or a fail-closed historical projection."""
        if self._command_bus is None or diff.clone_path is None:
            return self._history_policy.fail_closed(pr, diff)
        result = self._command_bus.dispatch(
            AuditRemediationCommand(
                prior_items=list(pr.historical_findings()),
                prior_suggestions=list(pr.historical_suggestions()),
                prior_lifecycles=pr.lifecycles,
                repo_path=diff.clone_path,
                changed_files=diff.changed_paths,
                review_session=datetime.now(UTC).strftime("%Y%m%d_%H%M%S"),
                base_sha=str(diff.base_sha) if diff.base_sha else "",
                current_sha=str(diff.head_sha),
            )
        )
        if self._valid(result, pr):
            return result
        return self._history_policy.fail_closed(pr, diff)

    def _valid(self, result: object, pr: PullRequest) -> bool:
        return isinstance(result, ReviewAuditResult) and self._history_policy.audit_covers_history(pr, result)
