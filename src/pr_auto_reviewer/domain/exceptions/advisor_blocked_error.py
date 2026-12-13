"""AdvisorBlockedError — the advisor blocked one conversation repeatedly."""

from pr_auto_reviewer.domain.exceptions.domain_error import DomainError
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult


class AdvisorBlockedError(DomainError):
    """Raised when the advisor blocks a conversation at its injected limit.

    This is a phase-local condition: the orchestrator restarts the
    offending phase instead of discarding the whole review sequence.
    """

    def __init__(
        self,
        message: str,
        checkpoint: PhaseResult | None = None,
    ) -> None:
        super().__init__(message)
        self.checkpoint = checkpoint
