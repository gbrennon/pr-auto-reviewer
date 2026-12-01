"""Primitive input data for scanning review-item commands."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ProcessIssueCommandsRequest:
    """Identify a pull request whose comments should be processed."""

    repository: str
    pull_request_number: int
