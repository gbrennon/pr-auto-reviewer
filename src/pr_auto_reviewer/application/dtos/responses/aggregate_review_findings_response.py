"""Primitive output data for an aggregated review."""

from dataclasses import dataclass

from pr_auto_reviewer.application.dtos.primitive_json import JsonObject


@dataclass(frozen=True)
class AggregateReviewFindingsResponse:
    """Aggregated review represented as JSON-shaped primitive data."""

    review: JsonObject
