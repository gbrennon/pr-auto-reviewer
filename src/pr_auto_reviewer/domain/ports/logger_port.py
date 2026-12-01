"""Domain-owned diagnostic logging contract."""

from collections.abc import Callable
from typing import Protocol

MessageLogger = Callable[[str], None]


class LoggerPort(Protocol):
    """Emit diagnostic messages at Linux syslog priorities."""

    emerg: MessageLogger
    alert: MessageLogger
    crit: MessageLogger
    err: MessageLogger
    warning: MessageLogger
    notice: MessageLogger
    info: MessageLogger
    debug: MessageLogger
