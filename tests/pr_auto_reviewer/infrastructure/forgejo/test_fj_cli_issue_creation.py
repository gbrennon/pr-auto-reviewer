from types import SimpleNamespace

import pytest

from pr_auto_reviewer.application.ports.outbound.issue_tracker_port import (
    IssueTrackerPort,
)
from pr_auto_reviewer.domain.exceptions.issue_creation_error import IssueCreationError
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId
from pr_auto_reviewer.infrastructure.forgejo.fj_cli_client import FjCliClient
from pr_auto_reviewer.infrastructure.forgejo.issue_tracker import ForgejoIssueTracker


class TestFjCliIssueCreation:
    """Verify issue creation through the real CLI adapter chain."""

    def test_returns_issue_from_stderr_number(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            "pr_auto_reviewer.infrastructure.forgejo.subprocess_command_runner.subprocess.run",
            lambda command, **kwargs: SimpleNamespace(
                stdout="", stderr="created issue #123: Test issue\n", returncode=0,
            ),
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
    def test_rejects_malformed_number(
        self, monkeypatch: pytest.MonkeyPatch, stderr: str,
    ) -> None:
        monkeypatch.setattr(
            "pr_auto_reviewer.infrastructure.forgejo.subprocess_command_runner.subprocess.run",
            lambda command, **kwargs: SimpleNamespace(
                stdout="", stderr=stderr, returncode=0,
            ),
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
