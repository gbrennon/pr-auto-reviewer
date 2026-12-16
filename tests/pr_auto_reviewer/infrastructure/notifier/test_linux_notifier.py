"""Tests for LinuxNotifier using injected fake callable."""

import subprocess
from typing import Any

import pytest

from tests.fakes.fake_logger import FakeLogger
from pr_auto_reviewer.infrastructure.notifier.linux_notifier import LinuxNotifier


class _FakeRunCommand:
    """Callable fake that records subprocess arguments."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []
        self.kwargs: list[dict[str, Any]] = []

    def __call__(self, args: list[str], **kwargs: Any) -> None:
        self.calls.append(args)
        self.kwargs.append(kwargs)


@pytest.fixture
def fake_run_command() -> _FakeRunCommand:
    """Fixture that records calls to a fake subprocess.run."""
    return _FakeRunCommand()


@pytest.fixture
def fake_logger() -> FakeLogger:
    """Fixture that records notifier diagnostics."""
    return FakeLogger()


class TestLinuxNotifier:
    def test_notify_success_calls_notify_send(self, fake_run_command, fake_logger):
        notifier = LinuxNotifier(logger=fake_logger, run_command=fake_run_command)
        notifier.notify_success("Review complete", "PR #42 in my/repo")
        assert len(fake_run_command.calls) == 1
        assert fake_run_command.calls[0] == [
            "notify-send",
            "pr-auto-reviewer: Review complete",
            "PR #42 in my/repo",
        ]
        assert fake_run_command.kwargs[0]["check"] is True

    def test_notify_error_calls_notify_send_with_context(self, fake_run_command, fake_logger):
        notifier = LinuxNotifier(logger=fake_logger, run_command=fake_run_command)
        notifier.notify_error("step1", ValueError("bad"))
        assert len(fake_run_command.calls) == 1
        assert fake_run_command.calls[0][0] == "notify-send"
        assert "ERROR" in fake_run_command.calls[0][1]
        assert "step1: bad" in fake_run_command.calls[0][2]
        assert fake_run_command.kwargs[0]["check"] is True

    def test_notify_success_logs_delivery_failure(self, fake_logger):
        def fail_to_notify(*args: Any, **kwargs: Any) -> None:
            del kwargs
            raise subprocess.CalledProcessError(
                returncode=1,
                cmd=args[0],
                stderr=b"notification daemon unavailable",
            )

        notifier = LinuxNotifier(run_command=fail_to_notify, logger=fake_logger)

        notifier.notify_success("Review complete", "PR #42")

        assert fake_logger.calls[0][0] == "err"
        assert (
            "Desktop notification failed for pr-auto-reviewer: Review complete"
            in fake_logger.calls[0][1]
        )
        assert "returned non-zero exit status 1" in fake_logger.calls[0][1]
