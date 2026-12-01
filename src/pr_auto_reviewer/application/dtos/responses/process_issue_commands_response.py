"""Primitive result data for scanning pull request comments."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ProcessIssueCommandsResponse:
    """Count comments scanned for review-item commands."""

    comments_scanned: int
