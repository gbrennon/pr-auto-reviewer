"""Primitive output data for a next-phase manager brief."""

from dataclasses import dataclass


@dataclass(frozen=True)
class BriefNextPhaseResponse:
    """Return an assignment without exposing domain values."""

    assignment: str
