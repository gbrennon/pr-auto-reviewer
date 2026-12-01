"""Primitive output data for a registered tracker issue."""

from dataclasses import dataclass


@dataclass(frozen=True)
class RegisterIssueResponse:
    """Registered issue data without domain entities or value objects."""

    issue_id: int
    repository: str
    title: str
    body: str
    source_repository: str
    source_pull_request_number: int
    source_item_id: str
    is_closed: bool
