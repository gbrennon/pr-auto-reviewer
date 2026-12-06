"""Tests for the Forgejo CLI transport adapter."""

from dataclasses import dataclass

import pytest

from pr_auto_reviewer.application.ports.outbound.issue_tracker_port import (
    IssueTrackerPort,
)
from pr_auto_reviewer.domain.exceptions.issue_creation_error import IssueCreationError
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId
from pr_auto_reviewer.infrastructure.client.remote_host_backoff import (
    RemoteHostBackoff,
)
from pr_auto_reviewer.infrastructure.forgejo.fj_cli_client import FjCliClient
from pr_auto_reviewer.infrastructure.forgejo.issue_tracker import ForgejoIssueTracker


class _Clock:
    def __init__(self) -> None:
        self.value = 100.0
        self.sleeps: list[float] = []

    def now(self) -> float:
        return self.value

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.value += seconds


@dataclass
class FakeCommandRunner:
    """Return deterministic fj command results."""

    stdout: str = "{}"
    failures_remaining: int = 0
    calls: list[list[str]] | None = None

    def run(self, command: list[str], input_text: str | None = None) -> str:
        del input_text
        if self.failures_remaining:
            self.failures_remaining -= 1
            raise RuntimeError("remote command failed")
        if self.calls is None:
            self.calls = []
        self.calls.append(command)
        return self.stdout


@dataclass
class FakeCompletedProcess:
    """Represent a successful subprocess result from ``fj``."""

    stdout: str = ""
    stderr: str = ""
    returncode: int = 0


@dataclass
class FakeSubprocess:
    """Return a controlled result from the real subprocess runner."""

    stderr: str
    calls: list[list[str]]

    def run(self, command: list[str], **kwargs: object) -> FakeCompletedProcess:
        del kwargs
        self.calls.append(command)
        return FakeCompletedProcess(stderr=self.stderr)


class TestFjCliClient:
    """Verify Forgejo CLI command construction."""

    def test_pull_request_view_uses_fj_pr_view(self) -> None:
        runner = FakeCommandRunner(stdout='{"number": 42}')
        client = FjCliClient(runner=runner)

        result = client.get("/repos/owner/repo/pulls/42")

        assert result == {"number": 42}
        assert runner.calls == [["fj", "pr", "view", "owner/repo#42"]]

    def test_comment_post_uses_fj_pr_comment(self) -> None:
        runner = FakeCommandRunner(stdout="commented")
        client = FjCliClient(runner=runner)

        result = client.post(
            "/repos/owner/repo/issues/42/comments", {"body": "Looks good"}
        )

        assert result == {}
        assert runner.calls == [["fj", "pr", "comment", "owner/repo#42", "Looks good"]]

    def test_issue_create_returns_remote_issue_number_from_stderr(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        fake_subprocess = FakeSubprocess(
            stderr="created issue #123: Test issue\n", calls=[],
        )
        monkeypatch.setattr(
            "pr_auto_reviewer.infrastructure.forgejo.subprocess_command_runner.subprocess.run",
            fake_subprocess.run,
        )
        tracker: IssueTrackerPort = ForgejoIssueTracker(FjCliClient())

        issue = tracker.create(
            "owner/repo",
            "Test issue",
            "Issue body",
            source_pr_id=PullRequestId(repository="owner/repo", number=42),
            source_item_id="finding-1",
        )

        assert issue.id == 123
        assert issue.repository == "owner/repo"
        assert fake_subprocess.calls == [[
            "fj",
            "issue",
            "create",
            "--repo",
            "owner/repo",
            "--no-template",
            "Test issue",
            "--body",
            "Issue body",
        ]]

    @pytest.mark.parametrize(
        "stderr",
        (
            "",
            "created issue #123",
            "created issue #0: Test issue",
            "created issue #-1: Test issue",
            "created issue #not-a-number: Test issue",
            "created issue #123: Test issue; created issue #124: Other",
        ),
    )
    def test_issue_create_rejects_malformed_remote_issue_number(
        self, monkeypatch: pytest.MonkeyPatch, stderr: str,
    ) -> None:
        fake_subprocess = FakeSubprocess(stderr=stderr, calls=[])
        monkeypatch.setattr(
            "pr_auto_reviewer.infrastructure.forgejo.subprocess_command_runner.subprocess.run",
            fake_subprocess.run,
        )
        tracker: IssueTrackerPort = ForgejoIssueTracker(FjCliClient())

        with pytest.raises(IssueCreationError):
            tracker.create(
                "owner/repo",
                "Test issue",
                "Issue body",
                source_pr_id=PullRequestId(repository="owner/repo", number=42),
                source_item_id="finding-1",
            )

    def test_command_failures_use_shared_remote_backoff(self) -> None:
        clock = _Clock()
        backoff = RemoteHostBackoff(
            threshold=4, clock=clock.now, sleeper=clock.sleep,
        )
        runner = FakeCommandRunner(failures_remaining=3)
        client = FjCliClient(runner=runner, remote_host_backoff=backoff)

        for _ in range(3):
            try:
                client.get("/repos/owner/repo/pulls/42")
            except RuntimeError:
                pass
            else:
                raise AssertionError("expected CLI command failure")

        assert client.get("/repos/owner/repo/pulls/42") == {}
        assert clock.sleeps == [60.0, 120.0, 180.0]
