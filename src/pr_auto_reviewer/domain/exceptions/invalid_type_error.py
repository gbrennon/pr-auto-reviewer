"""Raised when a value has an invalid runtime type."""


class InvalidTypeError(ValueError, TypeError):
    """Identify invalid types while remaining compatible with ValueError callers."""
