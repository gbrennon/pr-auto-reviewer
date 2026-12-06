from pathlib import Path
from typing import Any

import pytest

from pr_auto_reviewer.application.dtos.requests.review_pull_request_request import (
    ReviewPullRequestRequest,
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
from pr_auto_reviewer.application.services.finding_aggregator_service import (
    FindingAggregatorService,
)
from pr_auto_reviewer.application.services.multi_phase_review_dependencies import (
    MultiPhaseReviewDependencies,
)
from pr_auto_reviewer.application.services.multi_phase_review_runner import (
    MultiPhaseReviewRunner,
)
from pr_auto_reviewer.application.services.review_pull_request_service import (
    ReviewPullRequestDependencies,
    ReviewPullRequestService,
)
from pr_auto_reviewer.domain.entities.pull_request import PullRequest
from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.fragments.entities.composed_prompt import ComposedPrompt
from pr_auto_reviewer.domain.messages.commands.aggregate_review_findings_command import (
    AggregateReviewFindingsCommand,
)
from pr_auto_reviewer.domain.messages.commands.run_agent_conversation_command import (
    RunAgentConversationCommand,
)
from pr_auto_reviewer.domain.messages.commands.run_multi_phase_review_command import (
    RunMultiPhaseReviewCommand,
)
from pr_auto_reviewer.domain.messages.commands.verify_findings_command import (
    VerifyFindingsCommand,
)
from pr_auto_reviewer.domain.value_objects.comment_id import CommentId
from pr_auto_reviewer.domain.value_objects.commit_sha import CommitSha
from pr_auto_reviewer.domain.value_objects.issue_category import IssueCategory
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.pull_request_diff import PullRequestDiff
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId
from pr_auto_reviewer.domain.value_objects.review_phase import ReviewPhase
from pr_auto_reviewer.domain.value_objects.review_plan import ReviewPlan
from pr_auto_reviewer.infrastructure.command_bus.aggregate_review_findings_command_adapter import (
    AggregateReviewFindingsCommandAdapter,
)
from pr_auto_reviewer.infrastructure.command_bus.in_memory_command_bus import (
    InMemoryCommandBus,
)
from pr_auto_reviewer.infrastructure.command_bus.run_multi_phase_review_command_adapter import (
    RunMultiPhaseReviewCommandAdapter,
)
from pr_auto_reviewer.infrastructure.review_publishers.reason_factory import (
    ReasonFactory,
)
from tests.pr_auto_reviewer.application.services.fake_logger import FakeLoggerPort


class PhaseResultHandler:
    def __init__(self, result: PhaseResult) -> None:
        self._result = result

    def __call__(self, command: RunAgentConversationCommand) -> PhaseResult:
        return self._result


class PullRequestRepositoryFake(PullRequestRepositoryPort):
    def __init__(self) -> None:
        self.saved: PullRequest | None = None

    def find(self, pr_id: PullRequestId) -> PullRequest | None:
        return self.saved

    def claim_comment(
        self, pr_id: PullRequestId, comment_id: CommentId
    ) -> PullRequest | None:
        current = self.find(pr_id)
        if current is None or current.is_comment_processed(comment_id):
            return None
        claimed = current.mark_comment_processed(comment_id)
        self.save(claimed)
        return claimed

    def save(self, pr: PullRequest) -> None:
        self.saved = pr

    def reset(self) -> None:
        self.saved = None


class ChangesetFetcherFake(ChangesetFetcherPort):
    def __init__(self, diff: PullRequestDiff) -> None:
        self._diff = diff

    def fetch(self, pr_id: PullRequestId, sha: CommitSha) -> PullRequestDiff:
        return self._diff


class ReviewContextFactoryFake(ReviewContextFactoryPort):
    def build(
        self,
        pr_id: PullRequestId,
        diff: PullRequestDiff,
        pr_title: str | None = None,
        pr_description: str | None = None,
        target_branch: str = "",
    ) -> ComposedPrompt:
        return ComposedPrompt(
            content="review content",
            fragments_used=[],
            total_tokens=1,
        )


class LlmReviewFake(LlmReviewPort):
    def review(self, diff: PullRequestDiff, context: Any):
        raise AssertionError("single-turn review should not run")

    def review_prompt(self, prompt: ComposedPrompt):
        raise AssertionError("single-turn review should not run")

    def _resolve_model(self) -> str:
        return "test-model"


class ReviewPublisherFake(ReviewPublisherPort):
    def __init__(self) -> None:
        self.review = None

    def publish(
        self,
        pr_id: PullRequestId,
        review,
        diff: PullRequestDiff | None = None,
    ) -> None:
        self.review = review


@pytest.mark.e2e
class TestRelativeMetadataPathsE2E:
    def test_review_command_publishes_relative_metadata_paths(
        self, tmp_path: Path,
    ) -> None:
        changed_path = "pyproject.toml"
        related_path = "crates/application/src/services/run_workflow_service.rs"
        unrelated_path = "src/unrelated.py"
        changed_file = tmp_path / changed_path
        changed_file.write_text("[project]\n")
        related_absolute_path = tmp_path / related_path
        related_absolute_path.parent.mkdir(parents=True)
        related_absolute_path.write_text("pub struct RunWorkflowService;\n")
        unrelated_absolute_path = tmp_path / unrelated_path
        unrelated_absolute_path.parent.mkdir(parents=True)
        unrelated_absolute_path.write_text("VALUE = 1\n")
        pr_id = PullRequestId(repository="owner/repo", number=153)
        head_sha = CommitSha("abc123")
        diff = PullRequestDiff(
            pr_id=pr_id,
            head_sha=head_sha,
            diff_content="diff --git a/pyproject.toml b/pyproject.toml\n",
            file_contents={changed_path: changed_file.read_text()},
            clone_path=tmp_path,
        )
        phase_result = PhaseResult(
            items=[ReviewFinding(
                severity=ItemSeverity.MINOR,
                category=IssueCategory.GENERAL,
                file_path=changed_path,
                description="Grounded finding",
                id="finding-1",
            )],
            llm_verdict="approved",
            llm_reason="A grounded finding was reviewed.",
            llm_summary="Suggestions and praise retain repository-relative paths.",
            llm_suggestions=[
                {
                    "file": str(related_absolute_path),
                    "description": (
                        "The pyproject.toml configuration is related to this "
                        "service boundary."
                    ),
                },
                {
                    "file": str(unrelated_absolute_path),
                    "description": "Improve this module's organization.",
                },
            ],
            llm_praise=[
                {"file": str(related_absolute_path), "description": "praise"},
            ],
        )
        aggregator = FindingAggregatorService(reason_factory=ReasonFactory())
        command_bus = InMemoryCommandBus({
            RunAgentConversationCommand: PhaseResultHandler(phase_result),
            AggregateReviewFindingsCommand: (
                AggregateReviewFindingsCommandAdapter(aggregator).execute
            ),
            VerifyFindingsCommand: lambda command: list(command.items),
        })
        dependencies = MultiPhaseReviewDependencies(
            command_bus=command_bus,
            tool_factory=lambda repo_path, changed_files, base_sha: object(),
            logger=FakeLoggerPort(),
        )
        runner = MultiPhaseReviewRunner(dependencies)
        plan = ReviewPlan(
            phases=(ReviewPhase(
                phase_id="architect",
                phase_name="Architecture Review",
                system_prompt="",
            ),),
            methodology="m",
            suggestions_phase_id="architect",
        )
        command_bus.register(
            RunMultiPhaseReviewCommand,
            RunMultiPhaseReviewCommandAdapter(runner).execute,
        )
        publisher = ReviewPublisherFake()
        service = ReviewPullRequestService(ReviewPullRequestDependencies(
            pr_repository=PullRequestRepositoryFake(),
            changeset_fetcher=ChangesetFetcherFake(diff),
            review_context_factory=ReviewContextFactoryFake(),
            llm_review=LlmReviewFake(),
            review_publisher=publisher,
            logger=FakeLoggerPort(),
            command_bus=command_bus,
            plan=plan,
        ))

        service.execute(ReviewPullRequestRequest(
            repository=pr_id.repository,
            pull_request_number=pr_id.number,
            head_sha=head_sha.value,
            title="Review path output",
        ))

        assert publisher.review is not None
        assert len(publisher.review.suggestions) == 1
        assert publisher.review.suggestions[0].file_path == related_path
        assert publisher.review.praise[0].file_path == related_path
