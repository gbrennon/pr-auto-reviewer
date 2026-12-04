"""Project fail-closed review history lifecycle records."""

from __future__ import annotations

from dataclasses import replace

from ..entities.pull_request import PullRequest
from ..entities.review_finding import ReviewFinding
from ..value_objects.pull_request_diff import PullRequestDiff
from ..value_objects.review_audit_result import ReviewAuditResult
from ..value_objects.review_finding_lifecycle import ReviewFindingLifecycle
from ..value_objects.review_finding_status import ReviewFindingStatus


class ReviewHistoryProjection:
    """Carry historical records forward when remediation auditing is unavailable."""

    def fail_closed(
        self, pr: PullRequest, diff: PullRequestDiff
    ) -> ReviewAuditResult:
        """Carry active history forward as open when auditing is unavailable."""
        audit_sha = str(diff.head_sha)
        lifecycles = tuple(
            lifecycle.audit(
                audit_sha,
                present=True,
                proof=False,
                explanation="Remediation audit was unavailable; record remains open.",
            )
            if lifecycle.is_active
            else lifecycle
            for lifecycle in pr.lifecycles
        )
        lifecycle_by_id = {
            lifecycle.item_id: lifecycle for lifecycle in lifecycles
        }
        return ReviewAuditResult(
            items=self._project_fail_closed(pr.historical_findings(), lifecycle_by_id),
            suggestions=self._project_fail_closed(
                pr.historical_suggestions(), lifecycle_by_id
            ),
            lifecycles=lifecycles,
        )

    def _project_fail_closed(
        self,
        records: tuple[ReviewFinding, ...],
        lifecycles: dict[str, ReviewFindingLifecycle],
    ) -> tuple[ReviewFinding, ...]:
        projected = []
        for record in records:
            lifecycle = lifecycles.get(record.id)
            if lifecycle is None:
                projected.append(
                    replace(
                        record,
                        status=(
                            ReviewFindingStatus.OPEN
                            if record.is_active
                            else record.status
                        ),
                    )
                )
                continue
            projected.append(
                replace(
                    record,
                    status=lifecycle.status,
                    status_explanation=lifecycle.status_explanation,
                )
            )
        return tuple(projected)
