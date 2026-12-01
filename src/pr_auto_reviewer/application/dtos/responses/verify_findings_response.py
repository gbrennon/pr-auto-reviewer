"""Primitive output data for verified review findings."""

from dataclasses import dataclass

from pr_auto_reviewer.application.dtos.primitive_json import JsonObject


@dataclass(frozen=True)
class VerifyFindingsResponse:
    """Verified review items represented as JSON-shaped primitive data."""

    items: tuple[JsonObject, ...]
