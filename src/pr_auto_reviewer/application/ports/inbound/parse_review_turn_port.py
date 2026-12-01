"""ParseReviewTurnPort — inbound port for parsing a single LLM conversation turn."""

from typing import Protocol

from pr_auto_reviewer.application.dtos.requests.parse_review_turn_request import (
    ParseReviewTurnRequest,
)
from pr_auto_reviewer.application.dtos.responses.parse_review_turn_response import (
    ParseReviewTurnResponse,
)


class ParseReviewTurnPort(Protocol):
    """Parse raw LLM content into primitive response data."""

    def execute(
        self, request: ParseReviewTurnRequest,
    ) -> ParseReviewTurnResponse:
        ...
