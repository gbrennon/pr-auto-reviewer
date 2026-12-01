"""Owned LoggerPort fake for application-service tests."""

from __future__ import annotations


class FakeLoggerPort:
    """Record structured logger calls without relying on process logging."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def emerg(self, message: str) -> None:
        self._record("emerg", message)

    def alert(self, message: str) -> None:
        self._record("alert", message)

    def crit(self, message: str) -> None:
        self._record("crit", message)

    def err(self, message: str) -> None:
        self._record("err", message)

    def warning(self, message: str) -> None:
        self._record("warning", message)

    def notice(self, message: str) -> None:
        self._record("notice", message)

    def info(self, message: str) -> None:
        self._record("info", message)

    def debug(self, message: str) -> None:
        self._record("debug", message)

    def _record(self, level: str, message: str) -> None:
        self.calls.append((level, message))
