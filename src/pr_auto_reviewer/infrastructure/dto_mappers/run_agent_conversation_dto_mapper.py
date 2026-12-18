"""Map agent-conversation DTOs to and from domain messages and results."""

from __future__ import annotations

from pathlib import Path

from pr_auto_reviewer.application.dtos.primitive_json import JsonObject
from pr_auto_reviewer.application.dtos.requests.run_agent_conversation_request import (
    RunAgentConversationRequest,
)
from pr_auto_reviewer.application.dtos.responses.run_agent_conversation_response import (
    RunAgentConversationResponse,
)
from pr_auto_reviewer.application.dtos.review_finding_mapper import ReviewFindingMapper
from pr_auto_reviewer.application.ports.outbound.run_agent_conversation_dto_mapper_port import (
    RunAgentConversationDtoMapperPort,
)
from pr_auto_reviewer.application.ports.outbound.tool_execution_port import (
    ToolExecutionPort,
)
from pr_auto_reviewer.domain.messages.commands.run_agent_conversation_command import (
    RunAgentConversationCommand,
)
from pr_auto_reviewer.domain.value_objects.conversation_purpose import (
    ConversationPurpose,
)
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.review_finding_rejection import (
    ReviewFindingRejection,
)
from pr_auto_reviewer.domain.value_objects.review_finding_rejection_kind import (
    ReviewFindingRejectionKind,
)


class RunAgentConversationDtoMapper(RunAgentConversationDtoMapperPort):
    """Translate agent-conversation DTOs while retaining tool execution internally."""

    def __init__(self, item_mapper: ReviewFindingMapper | None = None) -> None:
        self._item_mapper = item_mapper or ReviewFindingMapper()

    def to_command(
        self,
        request: RunAgentConversationRequest,
        tool_execution: ToolExecutionPort,
    ) -> RunAgentConversationCommand:
        """Build a domain command using the separately injected tool executor."""
        return RunAgentConversationCommand(
            system_prompt=request.system_prompt,
            repo_path=Path(request.repo_path),
            changed_files=list(request.changed_files),
            tool_execution=tool_execution,
            review_session=request.review_session,
            model=request.model,
            phase_name=request.phase_name,
            purpose=ConversationPurpose(request.purpose),
            existing_item_ids=frozenset(request.existing_item_ids),
            coverage_files=request.coverage_files,
        )

    def to_response(self, result: PhaseResult) -> RunAgentConversationResponse:
        """Flatten every PhaseResult field to primitive response data."""
        return RunAgentConversationResponse(
            items=tuple(
                self._item_mapper.to_json(item) for item in result.items
            ),
            llm_verdict=result.llm_verdict,
            llm_reason=result.llm_reason,
            llm_summary=result.llm_summary,
            llm_suggestions=tuple(
                self._json_metadata(item) for item in result.llm_suggestions
            ),
            llm_praise=tuple(
                self._json_metadata(item) for item in result.llm_praise
            ),
            turn_count=result.turn_count,
            read_file_calls=result.read_file_calls,
            read_file_paths=tuple(result.read_file_paths),
            run_snippet_calls=result.run_snippet_calls,
            unread_changed_files=tuple(result.unread_changed_files),
            skip_reasons=tuple(result.skip_reasons),
            rejections=tuple(
                self._rejection_json(item) for item in result.rejections
            ),
            coverage_gaps=tuple(result.coverage_gaps),
            tool_actions=tuple(result.tool_actions),
        )

    def to_result(self, response: RunAgentConversationResponse) -> PhaseResult:
        """Reconstruct a domain PhaseResult from primitive response data."""
        return PhaseResult(
            items=[
                self._item_mapper.from_json(item) for item in response.items
            ],
            llm_verdict=response.llm_verdict,
            llm_reason=response.llm_reason,
            llm_summary=response.llm_summary,
            llm_suggestions=[
                self._domain_metadata(item) for item in response.llm_suggestions
            ],
            llm_praise=[
                self._domain_metadata(item) for item in response.llm_praise
            ],
            turn_count=response.turn_count,
            read_file_calls=response.read_file_calls,
            read_file_paths=tuple(response.read_file_paths),
            run_snippet_calls=response.run_snippet_calls,
            unread_changed_files=tuple(response.unread_changed_files),
            skip_reasons=list(response.skip_reasons),
            rejections=tuple(
                item
                for value in response.rejections
                if (item := self._rejection_domain(value)) is not None
            ),
            coverage_gaps=tuple(response.coverage_gaps),
            tool_actions=tuple(response.tool_actions),
        )

    def _rejection_json(self, rejection: ReviewFindingRejection) -> JsonObject:
        return {
            "raw_item_id": rejection.raw_item_id,
            "kind": rejection.kind.value,
            "message": rejection.message,
        }

    def _rejection_domain(self, value: JsonObject) -> ReviewFindingRejection | None:
        try:
            kind = ReviewFindingRejectionKind(str(value.get("kind", "")))
        except ValueError:
            return None
        return ReviewFindingRejection(
            raw_item_id=str(value.get("raw_item_id", "")),
            kind=kind,
            message=str(value.get("message", "")),
        )

    def _json_metadata(self, values: dict[str, str]) -> JsonObject:
        return dict(values)

    def _domain_metadata(self, values: JsonObject) -> dict[str, str]:
        return {
            key: value if isinstance(value, str) else str(value)
            for key, value in values.items()
        }
