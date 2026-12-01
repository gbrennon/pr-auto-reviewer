"""Behavioral tests for command-bus DTO adapters."""

from __future__ import annotations

from dataclasses import fields
from pathlib import Path
from types import SimpleNamespace
from typing import cast

from pr_auto_reviewer.application.dtos.requests.run_agent_conversation_request import (
    RunAgentConversationRequest,
)
from pr_auto_reviewer.application.dtos.requests.run_multi_phase_review_request import (
    RunMultiPhaseReviewRequest,
)
from pr_auto_reviewer.application.dtos.responses.run_agent_conversation_response import (
    RunAgentConversationResponse,
)
from pr_auto_reviewer.application.dtos.responses.run_multi_phase_review_response import (
    RunMultiPhaseReviewResponse,
)
from pr_auto_reviewer.application.ports.outbound.agent_conversation_command_runner_port import (
    AgentConversationCommandRunnerPort,
)
from pr_auto_reviewer.application.services.run_agent_conversation_dto_mapper import (
    RunAgentConversationDtoMapper,
)
from pr_auto_reviewer.application.services.run_multi_phase_review_dto_mapper import (
    RunMultiPhaseReviewDtoMapper,
)
from pr_auto_reviewer.domain.entities.review_item import ReviewItem
from pr_auto_reviewer.domain.entities.reviewer_agent import ReviewerAgent
from pr_auto_reviewer.domain.messages.commands.run_agent_conversation_command import (
    RunAgentConversationCommand,
)
from pr_auto_reviewer.domain.messages.commands.run_multi_phase_review_command import (
    RunMultiPhaseReviewCommand,
)
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.review_item_rejection import (
    ReviewItemRejection,
)
from pr_auto_reviewer.domain.value_objects.review_item_rejection_kind import (
    ReviewItemRejectionKind,
)
from pr_auto_reviewer.domain.value_objects.review_phase import ReviewPhase
from pr_auto_reviewer.domain.value_objects.review_plan import ReviewPlan
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict
from pr_auto_reviewer.infrastructure.command_bus.run_agent_conversation_command_adapter import (
    RunAgentConversationCommandAdapter,
)
from pr_auto_reviewer.infrastructure.command_bus.run_multi_phase_review_command_adapter import (
    RunMultiPhaseReviewCommandAdapter,
)


def _runner(recorded: list[RunAgentConversationCommand]):
    """Build a runner that records the unchanged domain command."""
    def run(command: RunAgentConversationCommand) -> PhaseResult:
        recorded.append(command)
        return PhaseResult(
            items=[
                ReviewItem(
                    severity="major",
                    category="bug",
                    file_path="src/main.py",
                    description="The branch is unreachable.",
                )
            ],
            llm_verdict="changes_requested",
            llm_reason="The branch is unreachable.",
            llm_summary="One issue found.",
            rejections=(
                ReviewItemRejection(
                    raw_item_id="candidate-1",
                    kind=ReviewItemRejectionKind.INVALID_PATH,
                    message="candidate rejected",
                ),
            ),
        )

    return SimpleNamespace(run=run)


def test_agent_request_response_schemas_contain_only_primitive_fields() -> None:
    fields_text = " ".join(
        repr(field.type)
        for schema in (
            RunAgentConversationRequest,
            RunAgentConversationResponse,
            RunMultiPhaseReviewRequest,
            RunMultiPhaseReviewResponse,
        )
        for field in fields(schema)
    )

    assert "Path" not in fields_text
    assert "Any" not in fields_text
    assert "ReviewPlan" not in fields_text
    assert "ReviewItem" not in fields_text


def test_agent_command_adapter_preserves_tool_executor_for_internal_runner() -> None:
    recorded: list[RunAgentConversationCommand] = []
    runner = cast(
        AgentConversationCommandRunnerPort,
        _runner(recorded),
    )
    tool_executor = SimpleNamespace(execute_tool=lambda call: call)
    command = RunAgentConversationCommand(
        system_prompt="Review the patch.",
        repo_path=Path("/repo"),
        changed_files=["src/main.py"],
        tool_execution=tool_executor,
        review_session="session",
    )

    result = RunAgentConversationCommandAdapter(runner).execute(command)

    assert result.items[0].description == "The branch is unreachable."
    assert recorded == [command]
    assert recorded[0].tool_execution is tool_executor
    assert result.llm_verdict == ReviewVerdict.CHANGES_REQUESTED.value

def test_agent_phase_result_mapping_is_lossless() -> None:
    item = ReviewItem(
        severity="major",
        category="bug",
        file_path="src/main.py",
        description="Handle the error.",
        line="8",
        id="f00d",
        current_code="raise error",
        suggested_fix="return error",
        root_cause="Missing branch.",
        reproduction="Call with invalid input.",
        acceptance_criteria="Invalid input is handled.",
        detection_method="Test.",
        status="resolved",
        status_explanation="Fixed in the follow-up.",
    )
    expected = PhaseResult(
        items=[item],
        llm_verdict="changes_requested",
        llm_reason="Reason",
        llm_summary="Summary",
        llm_suggestions=[{"description": "Suggestion", "line": "8"}],
        llm_praise=[{"description": "Praise", "file": "src/main.py"}],
        turn_count=4,
        read_file_calls=2,
        read_file_paths=("src/main.py",),
        run_snippet_calls=1,
        unread_changed_files=("src/other.py",),
        skip_reasons=["Rejected candidate."],
        rejections=(
            ReviewItemRejection(
                raw_item_id="candidate-1",
                kind=ReviewItemRejectionKind.INVALID_PATH,
                message="Rejected candidate.",
            ),
        ),
    )

    response = RunAgentConversationDtoMapper().to_response(expected)
    result = RunAgentConversationDtoMapper().to_result(response)

    assert result == expected


def test_multi_phase_command_adapter_maps_plan_history_and_review_losslessly() -> None:
    item = ReviewItem(
        severity="critical",
        category="security",
        file_path="src/main.py",
        description="Validate this input.",
        line="42",
        id="a1b2",
        current_code="unsafe(value)",
        suggested_fix="validate(value)",
        root_cause="Missing validation.",
        reproduction="Send malformed input.",
        acceptance_criteria="Malformed input is rejected.",
        detection_method="Static analysis.",
        status="open",
        status_explanation="Still active.",
    )
    command = RunMultiPhaseReviewCommand(
        plan=ReviewPlan(
            phases=(
                ReviewPhase(
                    phase_id="review",
                    phase_name="Review",
                    system_prompt="Inspect the patch.",
                    role=ReviewerAgent(),
                ),
            ),
            methodology="Ground every finding.",
            suggestions_phase_id="review",
            manager_brief="Start with changed files.",
        ),
        repo_path=Path("/repo"),
        changed_files=["src/main.py"],
        model="test-model",
        review_session="session",
        base_sha="abc123",
        existing_item_ids=frozenset({"old1"}),
        prior_items=[item],
        prior_suggestions=[item],
    )
    expected = CodeReview(
        verdict=ReviewVerdict.CHANGES_REQUESTED,
        reason="One risk remains.",
        summary="Security review.",
        items=[item],
        suggestions=[item],
        praise=[item],
        model_used="test-model",
    )
    mapper = RunMultiPhaseReviewDtoMapper()
    response = mapper.to_response(expected)
    seen: list[RunMultiPhaseReviewRequest] = []

    class _Orchestrator:
        def execute(
            self,
            request: RunMultiPhaseReviewRequest,
        ) -> RunMultiPhaseReviewResponse:
            seen.append(request)
            return response

    result = RunMultiPhaseReviewCommandAdapter(_Orchestrator()).execute(command)

    assert seen[0].repo_path == "/repo"
    assert seen[0].phases[0]["role"] == "reviewer"
    assert seen[0].prior_items[0]["acceptance_criteria"] == (
        "Malformed input is rejected."
    )
    assert result == expected
