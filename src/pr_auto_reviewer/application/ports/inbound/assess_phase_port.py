"""AssessPhasePort — the advisor grades a finished peer phase."""

from __future__ import annotations

from typing import Protocol

from pr_auto_reviewer.application.dtos.requests.assess_phase_request import (
    AssessPhaseRequest,
)
from pr_auto_reviewer.application.dtos.responses.assess_phase_response import (
    AssessPhaseResponse,
)


class AssessPhasePort(Protocol):
    """Grade a finished phase and return primitive assessment data."""

    def execute(self, request: AssessPhaseRequest) -> AssessPhaseResponse:
        """Return the advisor response for the finished phase."""
        ...