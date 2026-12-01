"""Primitive input data for parsing an LLM conversation turn."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ParseReviewTurnRequest:
    """Raw content to parse."""

    content: str
