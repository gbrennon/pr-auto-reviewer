"""Tests for the primitive pull-request review boundary DTOs."""

from dataclasses import fields
from pathlib import Path
from typing import cast

import pytest

from pr_auto_reviewer.application.dtos.requests.review_pull_request_request import (
    ReviewPullRequestRequest,
)
from pr_auto_reviewer.application.dtos.requests.run_multi_phase_review_request import (
    RunMultiPhaseReviewRequest,
)
from pr_auto_reviewer.application.dtos.responses.review_pull_request_response import (
    ReviewPullRequestResponse,
)
from pr_auto_reviewer.application.dtos.run_multi_phase_review_dto_mapper import (
    RunMultiPhaseReviewDtoMapper,
)
from pr_auto_reviewer.application.ports.outbound.changeset_fetcher_port import (
    ChangesetFetcherPort,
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
from pr_auto_reviewer.application.services.review_pull_request_service import (
    ReviewPullRequestDependencies,
    ReviewPullRequestService,
)
from pr_auto_reviewer.domain.messages.commands.review_pull_request_command import (
    ReviewPullRequestCommand,
)
from pr_auto_reviewer.domain.messages.commands.run_multi_phase_review_command import (
    RunMultiPhaseReviewCommand,
)
from pr_auto_reviewer.domain.value_objects.review_execution_control import (
    ReviewExecutionControl,
)
from pr_auto_reviewer.domain.value_objects.review_execution_result import (
    ReviewExecutionResult,
)
from pr_auto_reviewer.domain.value_objects.review_plan import ReviewPlan
from tests.fakes.fake_logger import FakeLogger


class TestReviewPullRequestRequest:
    def test_fields_are_primitive_values(self) -> None:
        request = ReviewPullRequestRequest(
            repository="owner/repo",
            pull_request_number=42,
            head_sha="abc123",
            title="Fix bug",
            description="Description",
            review_requested=True,
            force=True,
            target_branch="main",
            review_request_event_id=7,
            latest_review_id=8,
            latest_review_dismissed=True,
        )

        values = [getattr(request, field.name) for field in fields(request)]
        assert all(
            value is None or isinstance(value, (str, int, float, bool))
            for value in values
        )

    def test_multi_phase_mapper_preserves_execution_control_identity(self) -> None:
        control = ReviewExecutionControl(
            repository="owner/repo",
            pr_number=42,
            head_sha="abc123",
            review_start_time="2026-12-16T00:00:00+00:00",
            poll_interval_seconds=10,
            threshold_seconds=20,
            current_cycle=4,
        )
        command = RunMultiPhaseReviewCommand(
            plan=ReviewPlan(phases=(), methodology="inspect"),
            repo_path=Path("/repo"),
            changed_files=[],
            model="test-model",
            review_session="session-1",
            execution_control=control,
        )

        request = RunMultiPhaseReviewDtoMapper().to_request(command)
        restored = RunMultiPhaseReviewDtoMapper().to_command(request)

        assert request.execution_control is control
        assert restored.execution_control is control

    def test_rejects_removed_auditor_role(self) -> None:
        request = RunMultiPhaseReviewRequest(
            phases=(
                {
                    "phase_id": "audit",
                    "phase_name": "Audit",
                    "system_prompt": "audit",
                    "role": "auditor",
                },
            ),
            methodology="method",
            repo_path=".",
            changed_files=(),
            model="model",
            review_session="session",
        )

        with pytest.raises(ValueError, match="Unknown review phase role: auditor"):
            RunMultiPhaseReviewDtoMapper().to_command(request)


class TestReviewPullRequestServiceBoundary:
    def test_maps_primitive_request_and_response(self, monkeypatch) -> None:
        captured: dict[str, object] = {}

        class FakePorts:
            def find(self, _pr_id):
                raise AssertionError("execution should be replaced")

            def save(self, _pr):
                raise AssertionError("execution should be replaced")

            def reset(self):
                raise AssertionError("execution should be replaced")

            def fetch(self, _pr_id, _sha):
                raise AssertionError("execution should be replaced")

            def build(self, _pr_id, _diff, **_kwargs):
                raise AssertionError("execution should be replaced")

            def review(self, _diff, _context):
                raise AssertionError("execution should be replaced")

            def review_prompt(self, _prompt):
                raise AssertionError("execution should be replaced")

            def publish(self, _pr_id, _review, _diff=None):
                raise AssertionError("execution should be replaced")

        class FakeExecution:
            def __init__(self, dependencies) -> None:
                captured["dependencies"] = dependencies

            def run(self, command: ReviewPullRequestCommand) -> ReviewExecutionResult:
                captured["command"] = command
                return ReviewExecutionResult(reviewed=True, duration_seconds=2.5)

        monkeypatch.setattr(
            "pr_auto_reviewer.application.services.review_execution.ReviewExecution",
            FakeExecution,
        )
        fake_ports = FakePorts()
        service = ReviewPullRequestService(
            ReviewPullRequestDependencies(
                cast(PullRequestRepositoryPort, fake_ports),
                cast(ChangesetFetcherPort, fake_ports),
                cast(ReviewContextFactoryPort, fake_ports),
                cast(LlmReviewPort, fake_ports),
                cast(ReviewPublisherPort, fake_ports),
                logger=FakeLogger(),
            )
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
            description="Description",
            review_requested=True,
            force=True,
            target_branch="main",
            review_request_event_id=7,
            latest_review_id=8,
            latest_review_dismissed=True,
            execution_control=control,
        )

        response = service.execute(request)

        command = captured["command"]
        assert isinstance(command, ReviewPullRequestCommand)
        assert command.pr_id.repository == "owner/repo"
        assert command.pr_id.number == 42
        assert command.head_sha.value == "abc123"
        assert command.title == "Fix bug"
        assert command.description == "Description"
        assert command.review_requested is True
        assert command.force is True
        assert command.target_branch == "main"
        assert command.review_request_event_id == 7
        assert command.latest_review_id == 8
        assert command.latest_review_dismissed is True
        assert command.execution_control is control
        assert response == ReviewPullRequestResponse(
            reviewed=True,
            duration_seconds=2.5,
        )
