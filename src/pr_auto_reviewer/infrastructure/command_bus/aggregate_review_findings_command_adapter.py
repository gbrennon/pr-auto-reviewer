"""Adapt aggregate domain commands to the primitive inbound contract."""

from pr_auto_reviewer.application.dtos.requests.aggregate_review_findings_request import (
    AggregateReviewFindingsRequest,
)
from pr_auto_reviewer.application.ports.inbound.aggregate_review_findings_port import (
    AggregateReviewFindingsPort,
)
from pr_auto_reviewer.application.services.code_review_payload_codec import (
    CodeReviewPayloadCodec,
)
from pr_auto_reviewer.application.services.phase_result_payload_codec import (
    PhaseResultPayloadCodec,
)
from pr_auto_reviewer.application.services.review_item_payload_codec import (
    ReviewItemPayloadCodec,
)
from pr_auto_reviewer.domain.messages.commands.aggregate_review_findings_command import (
    AggregateReviewFindingsCommand,
)
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview


class AggregateReviewFindingsCommandAdapter:
    """Translate command-bus aggregate messages across the DTO boundary."""

    def __init__(self, aggregator: AggregateReviewFindingsPort) -> None:
        self._aggregator = aggregator

    def execute(self, command: AggregateReviewFindingsCommand) -> CodeReview:
        """Aggregate a domain command and restore its domain review result."""
        response = self._aggregator.execute(
            AggregateReviewFindingsRequest(
                items=tuple(
                    ReviewItemPayloadCodec.to_payload(item)
                    for item in command.items
                ),
                model_used=command.model_used,
                phase_result=PhaseResultPayloadCodec.to_payload(command.phase_result)
                if command.phase_result is not None else None,
                suggestions_phase_result=(
                    PhaseResultPayloadCodec.to_payload(command.suggestions_phase_result)
                    if command.suggestions_phase_result is not None else None
                ),
                repo_name=command.repo_name,
                pr_id=command.pr_id,
                repo_path=(str(command.repo_path) if command.repo_path is not None else None),
                changed_files=(
                    tuple(command.changed_files)
                    if command.changed_files is not None else None
                ),
            )
        )
        return CodeReviewPayloadCodec.from_payload(response.review)
