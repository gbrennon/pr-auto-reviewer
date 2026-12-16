"""LinuxNotifier — desktop notifications via notify-send."""

import subprocess
from collections.abc import Callable
from typing import Any

from pr_auto_reviewer.application.ports.outbound.notifier_port import NotifierPort
from pr_auto_reviewer.domain.ports.logger_port import LoggerPort


class LinuxNotifier(NotifierPort):
    def __init__(
        self,
        logger: LoggerPort,
        run_command: Callable[..., Any] | None = None,
    ) -> None:
        self._logger = logger
        self._run = run_command if run_command is not None else subprocess.run

    def notify_success(self, context: str, detail: str = "") -> None:
        self._notify(f"pr-auto-reviewer: {context}", detail)

    def notify_error(self, context: str, error: Exception) -> None:
        self._notify("pr-auto-reviewer: ERROR", f"{context}: {error}")

    def _notify(self, title: str, detail: str) -> None:
        try:
            self._run(
                ["notify-send", title, detail],
                capture_output=True,
                check=True,
                timeout=5,
            )
        except (OSError, subprocess.SubprocessError) as error:
            self._logger.err(f"Desktop notification failed for {title}: {error}")
