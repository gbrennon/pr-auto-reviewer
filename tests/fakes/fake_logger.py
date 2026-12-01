"""Fake LoggerPort that records message-only calls."""

from __future__ import annotations

from functools import partial

from pr_auto_reviewer.domain.ports.logger_port import MessageLogger


class FakeLogger:
    """Logger fake recording severity and formatted message pairs."""

    def __init__(self) -> None:
        calls: list[tuple[str, str]] = []
        self.calls = calls
        self.emerg: MessageLogger = partial(self._record, calls, "emerg")
        self.alert: MessageLogger = partial(self._record, calls, "alert")
        self.crit: MessageLogger = partial(self._record, calls, "crit")
        self.err: MessageLogger = partial(self._record, calls, "err")
        self.warning: MessageLogger = partial(self._record, calls, "warning")
        self.notice: MessageLogger = partial(self._record, calls, "notice")
        self.info: MessageLogger = partial(self._record, calls, "info")
        self.debug: MessageLogger = partial(self._record, calls, "debug")

    @staticmethod
    def _record(
        calls: list[tuple[str, str]], severity: str, message: str
    ) -> None:
        calls.append((severity, message))
