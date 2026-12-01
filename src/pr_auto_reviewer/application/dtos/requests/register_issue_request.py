"""Primitive input data for registering a tracker issue."""

from dataclasses import dataclass


@dataclass(frozen=True)
class RegisterIssueRequest:
    """Identify the pull request and review item to register."""

    repository: str
    pull_request_number: int
    issue_id: str
