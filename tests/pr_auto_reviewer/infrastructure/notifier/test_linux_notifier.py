"""Tests for LinuxNotifier using injected fake callable."""

from typing import Any

import pytest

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


class TestLinuxNotifier:
    def test_notify_success_calls_notify_send(self, fake_run_command):
        notifier = LinuxNotifier(run_command=fake_run_command)
        notifier.notify_success("Review complete", "PR #42 in my/repo")
        assert len(fake_run_command.calls) == 1
        assert fake_run_command.calls[0] == [
            "notify-send",
            "pr-auto-reviewer: Review complete",
            "PR #42 in my/repo",
        ]
        assert fake_run_command.kwargs[0]["check"] is True

    def test_notify_error_calls_notify_send_with_context(self, fake_run_command):
        notifier = LinuxNotifier(run_command=fake_run_command)
        notifier.notify_error("step1", ValueError("bad"))
        assert len(fake_run_command.calls) == 1
        assert fake_run_command.calls[0][0] == "notify-send"
        assert "ERROR" in fake_run_command.calls[0][1]
        assert "step1: bad" in fake_run_command.calls[0][2]
        assert fake_run_command.kwargs[0]["check"] is True
