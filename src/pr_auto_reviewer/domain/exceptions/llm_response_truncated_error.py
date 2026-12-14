"""Raised when the LLM stops because its output token limit was reached."""

from .llm_unavailable_error import LlmUnavailableError


class LlmResponseTruncatedError(LlmUnavailableError):
    """Raised when a streamed LLM response reaches its output token limit."""
