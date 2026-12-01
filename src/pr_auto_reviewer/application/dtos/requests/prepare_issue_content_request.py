"""Primitive input data for preparing tracker issue content."""

from dataclasses import dataclass


@dataclass(frozen=True)
class PrepareIssueContentRequest:
    """Identify a review item and its primitive review details."""

    repository: str
    pull_request_number: int
    item_id: str
    severity: str
    category: str
    file_path: str | None
    description: str
    line: str = ""
    current_code: str = ""
    suggested_fix: str = ""
    root_cause: str = ""
    reproduction: str = ""
    acceptance_criteria: str = ""
    detection_method: str = ""
    status: str = "open"
    status_explanation: str = ""
