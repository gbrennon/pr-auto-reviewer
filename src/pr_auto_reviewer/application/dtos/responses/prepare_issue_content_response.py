"""Primitive output data for prepared tracker issue content."""

from dataclasses import dataclass


@dataclass(frozen=True)
class PrepareIssueContentResponse:
    """Prepared tracker issue title and markdown body."""

    title: str
    body: str
