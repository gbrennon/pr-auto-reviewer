"""Inbound port for auditing historical review findings."""

from typing import Protocol

from pr_auto_reviewer.domain.messages.commands.audit_remediation_command import (
    AuditRemediationCommand,
)
from pr_auto_reviewer.domain.value_objects.review_audit_result import (
    ReviewAuditResult,
)


class AuditRemediationPort(Protocol):
    """Audit prior findings and suggestions against current code."""

    def execute(self, command: AuditRemediationCommand) -> ReviewAuditResult:
        ...
