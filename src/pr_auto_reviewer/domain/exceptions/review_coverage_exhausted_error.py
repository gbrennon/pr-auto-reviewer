"""Raised when exploration ends before the required files are covered."""

from __future__ import annotations

from collections.abc import Sequence

from .review_verdict_error import ReviewVerdictError


class ReviewCoverageExhaustedError(ReviewVerdictError):
    """Signal that a phase cannot produce a trustworthy verdict."""

    def __init__(
        self,
        phase_name: str,
        turn: int,
        tool_calls: int,
        missing_files: Sequence[str],
        cause: Exception | None = None,
    ) -> None:
        self.phase_name = phase_name
        self.turn = turn
        self.tool_calls = tool_calls
        self.missing_files = tuple(missing_files)
        self.cause = cause
        super().__init__(self._build_message())

    def _build_message(self) -> str:
        missing = ", ".join(self.missing_files) or "unknown files"
        cause_text = f"; cause: {self.cause}" if self.cause else ""
        return (
            f"Review phase {self.phase_name or '(unnamed)'} exhausted its "
            f"exploration/tool budget at turn {self.turn} after "
            f"{self.tool_calls} tool call(s) with incomplete coverage; "
            f"missing coverage: {missing}{cause_text}"
        )
