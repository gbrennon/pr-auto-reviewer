import json

from pr_auto_reviewer.application.services.turn_parser_service import TurnParserService
from pr_auto_reviewer.domain.messages.commands.parse_review_turn_command import (
    ParseReviewTurnCommand,
)
from pr_auto_reviewer.domain.value_objects.turn_kind import TurnKind
from pr_auto_reviewer.infrastructure.command_bus.parse_review_turn_command_adapter import (
    ParseReviewTurnCommandAdapter,
)
from pr_auto_reviewer.infrastructure.llm.review_response_parser import (
    ReviewResponseParser,
)


class TestParseReviewTurnCommandAdapter:
    def test_command_and_primitive_response_map_to_domain_result(self) -> None:
        content = json.dumps({
            "verdict": "approved",
            "reason": "No blocking issues found.",
            "summary": "The change is ready.",
            "items": [],
            "suggestions": [{"description": "Add another example."}],
            "praise": ["Clear separation of concerns"],
        })

        result = ParseReviewTurnCommandAdapter(
            TurnParserService(ReviewResponseParser())
        ).execute(ParseReviewTurnCommand(content=content))

        assert result.kind is TurnKind.VERDICT
        assert result.raw_items == []
        assert result.metadata == {
            "verdict": "approved",
            "reason": "No blocking issues found.",
            "summary": "The change is ready.",
            "suggestions": [{
                "file": "",
                "line": "",
                "description": "Add another example.",
                "current_code": "",
                "suggested_fix": "",
            }],
            "praise": [{
                "file": "",
                "line": "",
                "description": "Clear separation of concerns",
                "current_code": "",
                "suggested_fix": "",
            }],
        }
