"""Tests for the Forgejo CLI transport adapter."""

from dataclasses import dataclass

import pytest

from pr_auto_reviewer.infrastructure.client.remote_host_backoff import (
    RemoteHostBackoff,
)
from pr_auto_reviewer.infrastructure.forgejo.fj_cli_client import FjCliClient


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

    def test_pull_request_list_uses_fj_pr_search(self) -> None:
        runner = FakeCommandRunner(stdout='[{"number": 42}]')
        client = FjCliClient(runner=runner)

        result = client.get(
            "/repos/owner/repo/pulls",
            state="open",
            limit=100,
            repo="owner/repo",
        )

        assert result == [{"number": 42}]
        assert runner.calls == [
            ["fj", "pr", "search", "--repo", "owner/repo", "--state", "open"],
        ]

    def test_pull_request_comments_get_uses_fj_pr_view_comments(self) -> None:
        runner = FakeCommandRunner(stdout='[{"id": 7, "body": "Looks good"}]')
        client = FjCliClient(runner=runner)

        result = client.get("/repos/owner/repo/issues/42/comments")

        assert result == [{"id": 7, "body": "Looks good"}]
        assert runner.calls == [
            ["fj", "pr", "view", "owner/repo#42", "comments"],
        ]

    def test_pull_request_reviews_get_uses_fj_pr_review_list(self) -> None:
        runner = FakeCommandRunner(stdout='[{"id": 9, "body": "Approved"}]')
        client = FjCliClient(runner=runner)

        result = client.get("/repos/owner/repo/pulls/42/reviews")

        assert result == [{"id": 9, "body": "Approved"}]
        assert runner.calls == [
            ["fj", "pr", "review", "owner/repo#42", "list"],
        ]

    def test_pull_request_diff_uses_patch_output(self) -> None:
        runner = FakeCommandRunner(stdout="diff --git a/file b/file")
        client = FjCliClient(runner=runner)

        result = client.get_raw("/repos/owner/repo/pulls/42.diff")

        assert result == "diff --git a/file b/file"
        assert runner.calls == [
            ["fj", "pr", "view", "owner/repo#42", "diff", "--patch"],
        ]

    def test_timeline_get_fails_with_explicit_unsupported_error(self) -> None:
        runner = FakeCommandRunner()
        client = FjCliClient(runner=runner)

        with pytest.raises(RuntimeError, match="timeline"):
            client.get("/repos/owner/repo/issues/42/timeline")

        assert runner.calls is None

    def test_repository_list_fails_with_explicit_unsupported_error(self) -> None:
        runner = FakeCommandRunner()
        client = FjCliClient(runner=runner)

        with pytest.raises(RuntimeError, match="/user/repos"):
            client.get("/user/repos")

        assert runner.calls is None

    def test_formal_review_post_fails_with_explicit_unsupported_error(self) -> None:
        runner = FakeCommandRunner()
        client = FjCliClient(runner=runner)

        with pytest.raises(RuntimeError, match="formal review"):
            client.post(
                "/repos/owner/repo/pulls/42/reviews",
                {"event": "APPROVED", "body": "Approved"},
            )

        assert runner.calls is None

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
