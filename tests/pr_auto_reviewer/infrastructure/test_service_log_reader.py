from __future__ import annotations

from pathlib import Path

import pytest

from pr_auto_reviewer.infrastructure.service_logs.systemd_service_log_reader import (
    SystemdServiceLogReader,
)


class TestSystemdServiceLogReader:
    def test_read_normalizes_missing_journalctl_error(
        self, monkeypatch, tmp_path: Path,
    ) -> None:
        monkeypatch.setenv("PATH", str(tmp_path))

        with pytest.raises(RuntimeError, match="Failed to read service logs"):
            SystemdServiceLogReader("pr-auto-reviewer.service").read()

    def test_read_includes_nonzero_journalctl_detail(
        self, monkeypatch, tmp_path: Path,
    ) -> None:
        journalctl = tmp_path / "journalctl"
        journalctl.write_text(
            "#!/bin/sh\n"
            "echo 'permission denied' >&2\n"
            "exit 1\n",
        )
        journalctl.chmod(0o755)
        monkeypatch.setenv("PATH", str(tmp_path))

        with pytest.raises(RuntimeError, match="permission denied"):
            SystemdServiceLogReader("pr-auto-reviewer.service").read()
