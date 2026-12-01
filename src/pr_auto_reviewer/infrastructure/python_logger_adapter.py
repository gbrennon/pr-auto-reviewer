"""Python logging adapter for the domain logger port."""

import logging
from functools import partial
from typing import Final

from pr_auto_reviewer.domain.ports.logger_port import MessageLogger

EMERG_LEVEL: Final = 60
ALERT_LEVEL: Final = 55
CRIT_LEVEL: Final = 51
ERR_LEVEL: Final = 41
WARNING_LEVEL: Final = 31
NOTICE_LEVEL: Final = 25
INFO_LEVEL: Final = 20
DEBUG_LEVEL: Final = 10

_SEVERITIES: Final[dict[str, tuple[int, int]]] = {
    "emerg": (EMERG_LEVEL, 0),
    "alert": (ALERT_LEVEL, 1),
    "crit": (CRIT_LEVEL, 2),
    "err": (ERR_LEVEL, 3),
    "warning": (WARNING_LEVEL, 4),
    "notice": (NOTICE_LEVEL, 5),
    "info": (INFO_LEVEL, 6),
    "debug": (DEBUG_LEVEL, 7),
}

for _severity, (_level, _) in _SEVERITIES.items():
    logging.addLevelName(_level, _severity.upper())


class PythonLoggerAdapter:
    """Emit Python log records carrying their Linux syslog priority."""

    def __init__(self, logger: logging.Logger | None = None) -> None:
        self._logger = logger or logging.getLogger("pr_auto_reviewer")
        self.emerg: MessageLogger = partial(self._emit, "emerg")
        self.alert: MessageLogger = partial(self._emit, "alert")
        self.crit: MessageLogger = partial(self._emit, "crit")
        self.err: MessageLogger = partial(self._emit, "err")
        self.warning: MessageLogger = partial(self._emit, "warning")
        self.notice: MessageLogger = partial(self._emit, "notice")
        self.info: MessageLogger = partial(self._emit, "info")
        self.debug: MessageLogger = partial(self._emit, "debug")

    def _emit(self, severity: str, message: str) -> None:
        level, priority = _SEVERITIES[severity]
        self._logger.log(
            level,
            message,
            extra={"syslog_priority": priority},
        )
