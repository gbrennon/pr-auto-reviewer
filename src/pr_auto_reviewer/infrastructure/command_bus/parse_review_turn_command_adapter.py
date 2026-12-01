"""Adapt domain parser commands to the primitive inbound parser contract."""

from pr_auto_reviewer.application.dtos.requests.parse_review_turn_request import (
    ParseReviewTurnRequest,
)
from pr_auto_reviewer.application.ports.inbound.parse_review_turn_port import (
    ParseReviewTurnPort,
)
from pr_auto_reviewer.domain.messages.commands.parse_review_turn_command import (
    ParseReviewTurnCommand,
)
from pr_auto_reviewer.domain.value_objects.tool_call import ToolCall
from pr_auto_reviewer.domain.value_objects.turn_kind import TurnKind
from pr_auto_reviewer.domain.value_objects.turn_parse_result import TurnParseResult


class ParseReviewTurnCommandAdapter:
    """Translate command-bus messages across the parser's DTO boundary."""

    def __init__(self, parser: ParseReviewTurnPort) -> None:
        self._parser = parser

    def execute(self, command: ParseReviewTurnCommand) -> TurnParseResult:
        response = self._parser.execute(
            ParseReviewTurnRequest(content=command.content)
        )
        tool_call = (
            ToolCall(
                tool_name=response.tool_name,
                arguments=response.tool_arguments or {},
            )
            if response.tool_name is not None
            else None
        )
        return TurnParseResult(
            kind=TurnKind(response.kind),
            tool_call=tool_call,
            raw_items=(list(response.raw_items)
                       if response.raw_items is not None else None),
            metadata=response.metadata,
        )
