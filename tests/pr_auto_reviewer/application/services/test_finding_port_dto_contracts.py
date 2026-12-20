"""Focused tests for primitive aggregate and verify application boundaries."""

from __future__ import annotations

from dataclasses import fields
from pathlib import Path
from typing import Any, get_args, get_origin, get_type_hints

from pr_auto_reviewer.application.dtos.primitive_json import JsonObject
from pr_auto_reviewer.application.dtos.requests.aggregate_review_findings_request import (
    AggregateReviewFindingsRequest,
)
from pr_auto_reviewer.application.dtos.requests.verify_findings_request import (
    VerifyFindingsRequest,
)
from pr_auto_reviewer.application.dtos.responses.aggregate_review_findings_response import (
    AggregateReviewFindingsResponse,
)
from pr_auto_reviewer.application.dtos.responses.verify_findings_response import (
    VerifyFindingsResponse,
)
from pr_auto_reviewer.application.ports.inbound.aggregate_review_findings_port import (
    AggregateReviewFindingsPort,
)
from pr_auto_reviewer.application.ports.inbound.verify_findings_port import (
    VerifyFindingsPort,
)
from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.messages.commands.aggregate_review_findings_command import (
    AggregateReviewFindingsCommand,
)
from pr_auto_reviewer.domain.messages.commands.verify_findings_command import (
    VerifyFindingsCommand,
)
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.issue_category import IssueCategory
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.review_finding_rejection import (
    ReviewFindingRejection,
)
from pr_auto_reviewer.domain.value_objects.review_finding_rejection_kind import (
    ReviewFindingRejectionKind,
)
from pr_auto_reviewer.domain.value_objects.review_finding_status import (
    ReviewFindingStatus,
)
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict
from pr_auto_reviewer.infrastructure.command_bus.aggregate_review_findings_command_adapter import (
    AggregateReviewFindingsCommandAdapter,
)
from pr_auto_reviewer.infrastructure.command_bus.verify_findings_command_adapter import (
    VerifyFindingsCommandAdapter,
)

_ITEM_PAYLOAD: JsonObject = {
    "severity": "critical",
    "category": "security",
    "file_path": "src/secret.py",
    "description": "Secret is logged.",
    "line": "42",
    "id": "a1b2",
    "current_code": "logger.info(secret)",
    "suggested_fix": "Remove the log.",
    "root_cause": "Debug logging was retained.",
    "reproduction": "Run the command.",
    "acceptance_criteria": "No secret reaches logs.",
    "detection_method": "Static scan.",
    "status": "resolved",
    "status_explanation": "Fixed in the follow-up.",
}

_PHASE_PAYLOAD: JsonObject = {
    "items": [_ITEM_PAYLOAD],
    "llm_verdict": "changes_requested",
    "llm_reason": "The log leaks a secret.",
    "llm_summary": "One security issue remains.",
    "llm_suggestions": [{"file": "src/secret.py", "description": "Add a test."}],
    "llm_praise": [{"file": "src/secure.py", "description": "Good validation."}],
    "turn_count": 3,
    "read_file_calls": 2,
    "read_file_paths": ["src/secret.py"],
    "run_snippet_calls": 1,
    "rejections": [
        {
            "raw_item_id": "candidate-1",
            "kind": "invalid_path",
            "message": "candidate lacked an anchor",
        }
    ],
    "coverage_gaps": [],
    "unread_changed_files": [],
    "skip_reasons": ["candidate lacked an anchor"],
    "conversation_messages": [],
}
def _domain_item() -> ReviewFinding:
    return ReviewFinding(
        severity="critical",
        category="security",
        file_path="src/secret.py",
        description="Secret is logged.",
        line="42",
        id="a1b2",
        current_code="logger.info(secret)",
        suggested_fix="Remove the log.",
        root_cause="Debug logging was retained.",
        reproduction="Run the command.",
        acceptance_criteria="No secret reaches logs.",
        detection_method="Static scan.",
        status="resolved",
        status_explanation="Fixed in the follow-up.",
    )


def _assert_primitive_annotation(annotation: object) -> None:
    """Reject domain objects and Any in DTO field annotations."""
    assert annotation is not Any
    assert annotation not in {
        ReviewFinding,
        CodeReview,
        AggregateReviewFindingsCommand,
        VerifyFindingsCommand,
        PhaseResult,
        Path,
        ItemSeverity,
        IssueCategory,
        ReviewFindingStatus,
        ReviewVerdict,
    }
    if annotation is JsonObject:
        return
    origin = get_origin(annotation)
    if origin is None:
        assert annotation in {str, int, float, bool, None.__class__}
        return
    for argument in get_args(annotation):
        if argument not in (type(None), Ellipsis):
            _assert_primitive_annotation(argument)


def test_both_ports_expose_primitive_request_response_dtos() -> None:
    """Inbound ports contain no domain command/entity in their contracts."""
    for port, request, response in (
        (
            AggregateReviewFindingsPort,
            AggregateReviewFindingsRequest,
            AggregateReviewFindingsResponse,
        ),
        (VerifyFindingsPort, VerifyFindingsRequest, VerifyFindingsResponse),
    ):
        hints = get_type_hints(port.execute)
        assert hints["request"] is request
        assert hints["return"] is response
        for field in fields(request):
            _assert_primitive_annotation(field.type)
        for field in fields(response):
            _assert_primitive_annotation(field.type)


def test_aggregate_command_adapter_round_trips_every_review_field() -> None:
    """The legacy command bus receives a lossless domain review result."""
    review_payload: JsonObject = {
        "verdict": "changes_requested",
        "reason": "The log leaks a secret.",
        "summary": "One security issue remains.",
        "items": [_ITEM_PAYLOAD],
        "suggestions": [{"file_path": "src/secret.py", "description": "Add a test."}],
        "praise": [{"file_path": "src/secure.py", "description": "Good validation."}],
        "model_used": "review-model",
    }

    class Port:
        def execute(self, request: AggregateReviewFindingsRequest) -> AggregateReviewFindingsResponse:
            assert request.items == (_ITEM_PAYLOAD,)
            assert request.phase_result == _PHASE_PAYLOAD
            assert request.repo_path == "/repo"
            return AggregateReviewFindingsResponse(review=review_payload)

    result = AggregateReviewFindingsCommandAdapter(Port()).execute(
        AggregateReviewFindingsCommand(
            items=[_domain_item()],
            phase_result=PhaseResult(
                items=[_domain_item()],
                llm_verdict="changes_requested",
                llm_reason="The log leaks a secret.",
                llm_summary="One security issue remains.",
                llm_suggestions=[{"file": "src/secret.py", "description": "Add a test."}],
                llm_praise=[{"file": "src/secure.py", "description": "Good validation."}],
                turn_count=3,
                read_file_calls=2,
                read_file_paths=("src/secret.py",),
                run_snippet_calls=1,
                unread_changed_files=(),
                skip_reasons=["candidate lacked an anchor"],
                rejections=(
                    ReviewFindingRejection(
                        raw_item_id="candidate-1",
                        kind=ReviewFindingRejectionKind.INVALID_PATH,
                        message="candidate lacked an anchor",
                    ),
                ),
            ),
            suggestions_phase_result=None,
            model_used="review-model",
            repo_path=Path("/repo"),
            changed_files=["src/secret.py"],
        )
    )

    assert result.verdict is ReviewVerdict.CHANGES_REQUESTED
    assert result.reason == review_payload["reason"]
    assert result.summary == review_payload["summary"]
    assert result.model_used == review_payload["model_used"]
    assert result.items[0].__dict__ == _domain_item().__dict__
    assert result.suggestions[0].description == "Add a test."
    assert result.praise[0].description == "Good validation."


def test_verify_command_adapter_round_trips_every_review_finding_field() -> None:
    """The legacy command bus receives all primitive item fields unchanged."""
    class Port:
        def execute(self, request: VerifyFindingsRequest) -> VerifyFindingsResponse:
            assert request.items == (_ITEM_PAYLOAD,)
            assert request.repo_path == "/repo"
            return VerifyFindingsResponse(items=(request.items[0],))

    result = VerifyFindingsCommandAdapter(Port()).execute(
        VerifyFindingsCommand(
            items=[_domain_item()],
            repo_path=Path("/repo"),
            changed_files=["src/secret.py"],
            review_session="session",
            base_sha="base",
        )
    )

    assert len(result) == 1
    assert result[0].__dict__ == _domain_item().__dict__
