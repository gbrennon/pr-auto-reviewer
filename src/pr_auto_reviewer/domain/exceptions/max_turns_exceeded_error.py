"""MaxTurnsExceededError — a conversation exhausted its injected turn limit."""

from pr_auto_reviewer.domain.exceptions.llm_unavailable_error import (
    LlmUnavailableError,
)
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult


class MaxTurnsExceededError(LlmUnavailableError):
    """Raised when a conversation reaches its maximum turn count
    without producing a verdict.
    """

    def __init__(
        self,
        message: str,
        checkpoint: PhaseResult | None = None,
    ) -> None:
        super().__init__(message)
        self.checkpoint = checkpoint
