"""Verify review execution control identity at the service boundary."""

from types import SimpleNamespace
from typing import Any, cast

from pr_auto_reviewer.application.dtos.requests.review_pull_request_request import (
    ReviewPullRequestRequest,
)
from pr_auto_reviewer.application.services.review_pull_request_service import (
    ReviewPullRequestDependencies,
    ReviewPullRequestService,
)
from pr_auto_reviewer.domain.messages.commands.review_pull_request_command import (
    ReviewPullRequestCommand,
)
from pr_auto_reviewer.domain.value_objects.review_execution_control import (
    ReviewExecutionControl,
)
from pr_auto_reviewer.domain.value_objects.review_execution_result import (
    ReviewExecutionResult,
)


class _Execution:
    command: ReviewPullRequestCommand | None = None

    def __init__(self, _dependencies: object) -> None:
        pass

    def run(self, command: ReviewPullRequestCommand) -> ReviewExecutionResult:
        type(self).command = command
        return ReviewExecutionResult(reviewed=True, duration_seconds=1.0)


def test_service_dispatch_preserves_execution_control_identity(monkeypatch) -> None:
    monkeypatch.setattr(
        "pr_auto_reviewer.application.services.review_execution.ReviewExecution",
        _Execution,
    )
    control = ReviewExecutionControl(
        repository="owner/repo",
        pr_number=42,
        head_sha="abc123",
        review_start_time="2026-12-16T00:00:00+00:00",
        poll_interval_seconds=10,
        threshold_seconds=20,
        current_cycle=4,
    )
    request = ReviewPullRequestRequest(
        repository="owner/repo",
        pull_request_number=42,
        head_sha="abc123",
        title="Fix bug",
        execution_control=control,
    )
    def _unused(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("execution should be replaced")

    ports = SimpleNamespace(
        find=_unused,
        save=_unused,
        reset=_unused,
        fetch=_unused,
        build=_unused,
        review=_unused,
        review_prompt=_unused,
        publish=_unused,
    )
    service = ReviewPullRequestService(
        ReviewPullRequestDependencies(
            pr_repository=cast(Any, ports),
            changeset_fetcher=cast(Any, ports),
            review_context_factory=cast(Any, ports),
            llm_review=cast(Any, ports),
            review_publisher=cast(Any, ports),
            logger=cast(Any, ports),
        )
    )

    response = service.execute(request)

    assert _Execution.command is not None
    assert _Execution.command.execution_control is control
    assert response.reviewed is True
    assert response.duration_seconds == 1.0
