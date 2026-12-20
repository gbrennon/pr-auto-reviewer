"""Signal that a bounded review should checkpoint and pause."""

from __future__ import annotations

from pr_auto_reviewer.domain.exceptions.domain_error import DomainError
from pr_auto_reviewer.domain.value_objects.review_execution_control import (
    ReviewExecutionControl,
)


class ReviewPauseRequestedError(DomainError):
    """Raised after a completed model turn crosses the active-time boundary."""

    def __init__(
        self,
        message: str,
        control: ReviewExecutionControl,
        phase_name: str = "",
        completed_turn: int = 0,
    ) -> None:
        super().__init__(message)
        self.control = control
        self.phase_name = phase_name
        self.completed_turn = completed_turn
