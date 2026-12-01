"""BriefNextPhasePort — the manager assigns the task for the next phase."""

from __future__ import annotations

from typing import Protocol

from pr_auto_reviewer.application.dtos.requests.brief_next_phase_request import (
    BriefNextPhaseRequest,
)
from pr_auto_reviewer.application.dtos.responses.brief_next_phase_response import (
    BriefNextPhaseResponse,
)


class BriefNextPhasePort(Protocol):
    """Produce a focused task assignment for the upcoming phase."""

    def execute(self, request: BriefNextPhaseRequest) -> BriefNextPhaseResponse:
        """Return the assignment text for the upcoming phase."""
        ...