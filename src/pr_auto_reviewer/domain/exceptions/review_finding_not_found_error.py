"""Raised when a ReviewFinding is not found by its short ID within a review."""

from .domain_error import DomainError


class ReviewFindingNotFoundError(DomainError):
    """Raised when a ReviewFinding is not found by its short ID within a review."""
