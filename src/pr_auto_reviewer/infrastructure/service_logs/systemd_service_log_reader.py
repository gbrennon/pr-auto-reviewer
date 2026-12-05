from __future__ import annotations

import subprocess

from pr_auto_reviewer.application.ports.outbound.service_log_reader_port import (
    ServiceLogReaderPort,
)


class SystemdServiceLogReader(ServiceLogReaderPort):
    """Read recent entries from a user systemd service journal."""

    def __init__(self, service_name: str) -> None:
        self._service_name = service_name

    def read(self, limit: int = 200) -> str:
        """Return recent journal entries or raise a descriptive runtime error."""
        try:
            result = subprocess.run(
                [
                    "journalctl",
                    "--user",
                    "-u",
                    self._service_name,
                    "--no-pager",
                    "-n",
                    str(limit),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
        except OSError as error:
            raise RuntimeError(f"Failed to read service logs: {error}") from error
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()
            detail = detail or f"journalctl failed with exit code {result.returncode}"
            raise RuntimeError(f"Failed to read service logs: {detail}")
        return result.stdout
