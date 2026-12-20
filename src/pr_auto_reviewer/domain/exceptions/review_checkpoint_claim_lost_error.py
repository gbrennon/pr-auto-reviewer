"""Signal that a review lost ownership of its persisted checkpoint."""

from pr_auto_reviewer.domain.exceptions.domain_error import DomainError


class ReviewCheckpointClaimLostError(DomainError):
    """Raised when a stale execution can no longer persist its checkpoint."""
