"""Raised when the LLM repeatedly returns a response without review structure."""

from .llm_unavailable_error import LlmUnavailableError


class UnparseableReviewResponseError(LlmUnavailableError):
    """Raised when bounded parsing cannot recover a structured review response."""
