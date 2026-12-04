"""Tests for the primitive multi-phase review inbound port."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from pr_auto_reviewer.application.dtos.requests.run_multi_phase_review_request import (
    RunMultiPhaseReviewRequest,
)
from pr_auto_reviewer.application.services.multi_phase_review_orchestrator_service import (
    MultiPhaseReviewDependencies,
    MultiPhaseReviewOrchestratorService,
)
from pr_auto_reviewer.infrastructure.dto_mappers import RunMultiPhaseReviewDtoMapper
from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict
from tests.pr_auto_reviewer.application.services.fake_logger import FakeLoggerPort


class TestMultiPhaseReviewDtoPort:
    """Verify DTO requests are mapped through the orchestration runner."""

    def test_execute_maps_primitive_request_to_primitive_response(self) -> None:
        item = ReviewFinding(
            severity="major",
            category="bug",
            file_path="src/main.py",
            description="Handle the error.",
            id="a1b2",
        )
        expected = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="One issue remains.",
            summary="Review complete.",
            items=[item],
            suggestions=[item],
            praise=[item],
            model_used="test-model",
        )
        dependencies = MultiPhaseReviewDependencies(
            command_bus=MagicMock(),
            tool_factory=lambda _repo, _files, _base: MagicMock(),
            logger=FakeLoggerPort(),
        )
        runner = MagicMock()
        runner.run.return_value = expected
        service = MultiPhaseReviewOrchestratorService(
            dependencies,
            runner=runner,
            dto_mapper=RunMultiPhaseReviewDtoMapper(),
        )
        request = RunMultiPhaseReviewRequest(
            phases=(
                {
                    "phase_id": "review",
                    "phase_name": "Review",
                    "system_prompt": "Inspect the patch.",
                    "role": None,
                },
            ),
            methodology="Ground every finding.",
            repo_path=str(Path("/repo")),
            changed_files=("src/main.py",),
            model="test-model",
            review_session="session",
            manager_brief="Start with changed files.",
            existing_item_ids=("old1",),
            prior_items=(),
            prior_suggestions=(),
        )

        response = service.execute(request)

        assert response.verdict == "changes_requested"
        assert response.reason == expected.reason
        assert response.summary == expected.summary
        assert response.model_used == expected.model_used
        assert response.items == RunMultiPhaseReviewDtoMapper().to_response(
            expected
        ).items
