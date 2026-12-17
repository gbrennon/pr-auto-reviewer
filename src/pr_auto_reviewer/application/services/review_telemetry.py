"""Emit bounded, structured diagnostics for review execution."""

from __future__ import annotations

import math
from collections.abc import Sequence

from pr_auto_reviewer.domain.ports.logger_port import LoggerPort
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.tool_result import ToolResult


class ReviewTelemetry:
    """Write safe ``review_telemetry`` records through the domain logger."""

    _MAX_COUNTER = 10_000_000
    _MAX_DURATION_SECONDS = 1_000_000.0
    _MAX_FIELD_LENGTH = 128
    _MAX_HISTORY_TOKENS = 1_000_000

    def __init__(self, logger: LoggerPort) -> None:
        self._logger = logger

    def record_peer_llm_turn(
        self,
        *,
        review_session: str,
        phase_name: str,
        phase_index: int,
        turn: int,
        history_messages: int,
        estimated_history_tokens: int,
        response_chars: int,
        parse_kind: str,
        duration_seconds: float,
        verdict_nudged: bool,
        call_index: int | None = None,
        attempt: int | None = None,
        purpose: str = "",
    ) -> None:
        """Record one completed or failed peer model exchange."""
        self._emit(
            (
                ("event", "peer_llm_turn"),
                ("review_session", self._label(review_session)),
                ("phase_name", self._label(phase_name)),
                ("phase_index", self._counter(phase_index)),
                ("turn", self._counter(turn)),
                ("history_messages", self._counter(history_messages)),
                (
                    "estimated_history_tokens",
                    min(
                        self._counter(estimated_history_tokens),
                        self._MAX_HISTORY_TOKENS,
                    ),
                ),
                ("response_chars", self._counter(response_chars)),
                ("parse_kind", self._label(parse_kind)),
                ("duration_seconds", self._duration(duration_seconds)),
                ("verdict_nudged", verdict_nudged),
                *(
                    (("call_index", self._counter(call_index)),)
                    if call_index is not None
                    else ()
                ),
                *(
                    (("attempt", self._counter(attempt)),)
                    if attempt is not None
                    else ()
                ),
                *((("purpose", self._label(purpose)),) if purpose else ()),
            )
        )

    def record_transport_attempt(
        self,
        *,
        review_session: str,
        phase_name: str,
        call_index: int,
        attempt: int,
        history_messages: int,
        estimated_history_tokens: int,
        duration_seconds: float,
        outcome: str,
    ) -> None:
        """Record one bounded HTTP transport attempt."""
        self._emit(
            (
                ("event", "transport_attempt"),
                ("review_session", self._label(review_session)),
                ("phase_name", self._label(phase_name)),
                ("call_index", self._counter(call_index)),
                ("attempt", self._counter(attempt)),
                ("history_messages", self._counter(history_messages)),
                (
                    "estimated_history_tokens",
                    min(
                        self._counter(estimated_history_tokens),
                        self._MAX_HISTORY_TOKENS,
                    ),
                ),
                ("duration_seconds", self._duration(duration_seconds)),
                ("outcome", self._label(outcome)),
            )
        )

    def record_tool_turn(
        self,
        *,
        review_session: str,
        phase_name: str,
        phase_index: int,
        turn: int,
        tool_name: str,
        serialized_tool_result_size: int,
        result: ToolResult | None,
        duration_seconds: float,
        outcome: str = "completed",
    ) -> None:
        """Record one completed or failed repository-tool exchange."""
        stdout_size, stdout_truncated = self._stream_stats(result, "stdout")
        stderr_size, stderr_truncated = self._stream_stats(result, "stderr")
        self._emit(
            (
                ("event", "tool_turn"),
                ("review_session", self._label(review_session)),
                ("phase_name", self._label(phase_name)),
                ("phase_index", self._counter(phase_index)),
                ("turn", self._counter(turn)),
                ("tool_name", self._label(tool_name)),
                (
                    "serialized_tool_result_size",
                    self._counter(serialized_tool_result_size),
                ),
                ("stdout_size", stdout_size),
                ("stdout_truncated", stdout_truncated),
                ("stderr_size", stderr_size),
                ("stderr_truncated", stderr_truncated),
                ("duration_seconds", self._duration(duration_seconds)),
                (
                    "outcome",
                    self._label(
                        "error"
                        if result is not None and result.status == "error"
                        else outcome
                    ),
                ),
            )
        )

    def record_phase_attempt(
        self,
        *,
        review_session: str,
        phase_name: str,
        phase_index: int,
        attempt: int,
        elapsed_seconds: float,
        turns: int,
        read_file_calls: int,
        run_snippet_calls: int,
        outcome: str,
    ) -> None:
        """Record one phase attempt, including attempts that will be retried."""
        self._emit(
            (
                ("event", "phase_attempt"),
                ("review_session", self._label(review_session)),
                ("phase_name", self._label(phase_name)),
                ("phase_index", self._counter(phase_index)),
                ("attempt", self._counter(attempt)),
                ("elapsed_seconds", self._duration(elapsed_seconds)),
                ("turns", self._counter(turns)),
                ("read_file_calls", self._counter(read_file_calls)),
                ("run_snippet_calls", self._counter(run_snippet_calls)),
                ("outcome", self._label(outcome)),
            )
        )

    def record_publication_attempt(
        self,
        *,
        review_session: str,
        pr_identifier: str,
        duration_seconds: float,
        outcome: str,
        item_count: int,
        verdict: str,
    ) -> None:
        """Record one platform publication attempt without review contents."""
        self._emit(
            (
                ("event", "publication_attempt"),
                ("review_session", self._label(review_session)),
                ("pr_identifier", self._label(pr_identifier)),
                ("duration_seconds", self._duration(duration_seconds)),
                ("outcome", self._label(outcome)),
                ("item_count", self._counter(item_count)),
                ("verdict", self._label(verdict)),
            )
        )

    def estimate_history_tokens(
        self,
        messages: Sequence[ConversationMessage],
    ) -> int:
        """Estimate history tokens from bounded message character counts."""
        character_limit = self._MAX_HISTORY_TOKENS * 4
        characters = 0
        for message in messages:
            content = getattr(message, "content", "")
            if not isinstance(content, str):
                continue
            characters += min(len(content), character_limit - characters)
            if characters >= character_limit:
                break
        return min((characters + 3) // 4, self._MAX_HISTORY_TOKENS)

    def _stream_stats(
        self,
        result: ToolResult | None,
        stream: str,
    ) -> tuple[int, bool]:
        if result is None or not isinstance(result.data, dict):
            return 0, False
        value = result.data.get(stream)
        total = result.data.get(f"{stream}_total_chars")
        size = (
            total
            if isinstance(total, int) and not isinstance(total, bool)
            else (len(value) if isinstance(value, str) else 0)
        )
        truncated = result.data.get(f"{stream}_truncated") is True
        return self._counter(size), truncated

    def _emit(self, fields: tuple[tuple[str, object], ...]) -> None:
        try:
            self._logger.info(
                "review_telemetry "
                + " ".join(
                    f"{key}={self._format_value(value)}" for key, value in fields
                )
            )
        except AttributeError, OSError, RuntimeError, TypeError, ValueError:
            return

    def _format_value(self, value: object) -> str:
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, float):
            return f"{value:.3f}"
        return self._label(value)

    def _label(self, value: object) -> str:
        raw = "" if value is None else str(value)
        safe = "".join(
            character
            if character.isprintable() and character not in "= \t\r\n"
            else "_"
            for character in raw
        )
        return safe[: self._MAX_FIELD_LENGTH] or "-"

    def _counter(self, value: object) -> int:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return 0
        if isinstance(value, float) and not math.isfinite(value):
            return 0
        return max(0, min(int(value), self._MAX_COUNTER))

    def _duration(self, value: object) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return 0.0
        numeric = float(value)
        if not math.isfinite(numeric):
            return 0.0
        return max(0.0, min(numeric, self._MAX_DURATION_SECONDS))
