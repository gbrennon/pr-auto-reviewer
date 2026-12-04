from pathlib import Path

import pytest

from pr_auto_reviewer.application.services.finding_aggregator_service import (
    FindingAggregatorService,
)
from pr_auto_reviewer.application.services.multi_phase_review_dependencies import (
    MultiPhaseReviewDependencies,
)
from pr_auto_reviewer.application.services.multi_phase_review_runner import (
    MultiPhaseReviewRunner,
)
from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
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
from pr_auto_reviewer.domain.value_objects.issue_category import IssueCategory
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.review_phase import ReviewPhase
from pr_auto_reviewer.domain.value_objects.review_plan import ReviewPlan
from pr_auto_reviewer.infrastructure.command_bus.aggregate_review_findings_command_adapter import (
    AggregateReviewFindingsCommandAdapter,
)
from pr_auto_reviewer.infrastructure.command_bus.in_memory_command_bus import (
    InMemoryCommandBus,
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


@pytest.mark.integration
class TestMetadataPathIntegration:
    def test_public_orchestrator_normalizes_fallback_metadata_paths(
        self, tmp_path: Path,
    ) -> None:
        relative_path = "crates/application/src/services/run_workflow_service.rs"
        absolute_path = tmp_path / relative_path
        absolute_path.parent.mkdir(parents=True)
        absolute_path.write_text("pub struct RunWorkflowService;\n")
        phase_result = PhaseResult(
            items=[ReviewFinding(
                severity=ItemSeverity.MINOR,
                category=IssueCategory.GENERAL,
                file_path=relative_path,
                description="Grounded finding",
                id="finding-1",
            )],
            llm_verdict="approved",
            llm_reason="Explicit review reason",
            llm_summary="Explicit review summary",
            llm_suggestions=[
                {"file": str(absolute_path), "description": "suggestion"},
            ],
            llm_praise=[
                {"file": str(absolute_path), "description": "praise"},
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
        runner = MultiPhaseReviewRunner(
            MultiPhaseReviewDependencies(
                command_bus=command_bus,
                tool_factory=lambda repo_path, changed_files, base_sha: object(),
                logger=FakeLoggerPort(),
            )
        )
        plan = ReviewPlan(
            phases=(ReviewPhase(
                phase_id="architect",
                phase_name="Architecture Review",
                system_prompt="",
            ),),
            methodology="m",
            suggestions_phase_id="architect",
        )

        review = runner.run(RunMultiPhaseReviewCommand(
            plan=plan,
            repo_path=tmp_path,
            changed_files=[relative_path],
            model="test",
            review_session="integration-test",
        ))

        assert review.items[0].file_path == relative_path
        assert review.suggestions[0].file_path == relative_path
        assert review.praise[0].file_path == relative_path
