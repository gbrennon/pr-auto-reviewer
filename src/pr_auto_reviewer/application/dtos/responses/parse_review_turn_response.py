"""Primitive output data for parsing an LLM conversation turn."""

from dataclasses import dataclass

from pr_auto_reviewer.application.dtos.primitive_json import JsonObject


@dataclass(frozen=True)
class ParseReviewTurnResponse:
    """Parsed turn data represented without domain value objects."""

    kind: str
    tool_name: str | None
    tool_arguments: JsonObject | None
    raw_items: tuple[JsonObject, ...] | None
    metadata: JsonObject | None
