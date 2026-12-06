"""Forgejo CLI transport implementing the existing platform client surface."""

from __future__ import annotations

import json
import re
from typing import Any

from pr_auto_reviewer.infrastructure.client.git_platform_http_client import (
    GitPlatformHttpClient,
)
from pr_auto_reviewer.infrastructure.client.remote_host_backoff import (
    RemoteHostBackoff,
)

from .command_runner import CommandRunner
from .subprocess_command_runner import SubprocessCommandRunner


class FjCliClient(GitPlatformHttpClient):
    """Use authenticated ``fj`` pull-request commands instead of HTTP."""

    def __init__(
        self,
        *,
        client_label: str = "",
        runner: CommandRunner | None = None,
        remote_host_backoff: RemoteHostBackoff | None = None,
    ) -> None:
        super().__init__(
            "https://codeberg.org/api/v1",
            "",
            platform_mode="forgejo",
            client_label=client_label,
            remote_host_backoff=remote_host_backoff,
        )
        self._runner = runner or SubprocessCommandRunner()

    def get(
        self,
        path: str,
        headers: dict[str, str] | None = None,
        *,
        repo: str | None = None,
        **params: Any,
    ) -> Any:
        """Read a supported Forgejo resource through ``fj``."""
        del headers, repo
        output = self._run_remote_command(
            self._runner,
            self._view_command(path, params),
        )
        try:
            return json.loads(output)
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                "fj must provide machine-readable JSON for platform integration"
            ) from exc

    def get_raw(
        self,
        path: str,
        headers: dict[str, str] | None = None,
        *,
        repo: str | None = None,
    ) -> str:
        """Read a pull-request diff through ``fj pr view ... diff``."""
        del headers, repo
        return self._run_remote_command(self._runner, self._view_command(path))

    def post(
        self,
        path: str,
        body: dict[str, Any],
        *,
        repo: str | None = None,
    ) -> dict[str, Any]:
        """Publish comments or issues through supported ``fj`` commands."""
        match = re.match(r"/repos/([^/]+/[^/]+)/issues/(\d+)/comments$", path)
        if match:
            repository, number = match.groups()
            self._run_remote_command(
                self._runner,
                [
                    "fj", "pr", "comment", f"{repository}#{number}",
                    str(body.get("body", "")),
                ],
            )
            return {}
        if re.match(r"/repos/[^/]+/[^/]+/pulls/\d+/reviews$", path):
            raise RuntimeError(
                "fj CLI does not expose a command for POST "
                f"{path}; formal review publishing is unsupported"
            )
        if path.endswith("/issues") and repo:
            output = self._run_remote_command(
                self._runner,
                [
                    "fj", "issue", "create", "--repo", repo, "--no-template",
                    str(body.get("title", "")), "--body", str(body.get("body", "")),
                ],
            )
            return {"number": self._issue_number_from_output(output)}
        raise RuntimeError(f"fj CLI does not expose a command for POST {path}")

    @staticmethod
    def _issue_number_from_output(output: str) -> int:
        """Extract the positive issue number reported by ``fj issue create``."""
        if output.count("created issue #") != 1:
            raise RuntimeError("fj issue create returned malformed issue output")
        match = re.fullmatch(
            r"created issue #([1-9]\d*): .+", output.strip(),
        )
        if match is None:
            raise RuntimeError("fj issue create returned malformed issue output")
        return int(match.group(1))

    def is_capability_available(self, repo: str) -> bool:
        """Treat the authenticated fj session as the capability boundary."""
        del repo
        return True

    @staticmethod
    def _view_command(
        path: str,
        params: dict[str, Any] | None = None,
    ) -> list[str]:
        options = params if params is not None else {}
        FjCliClient._raise_if_unsupported_get_path(path)
        collection = FjCliClient._pull_request_collection_command(path, options)
        if collection is not None:
            return collection
        comments = FjCliClient._pull_request_comments_command(path)
        if comments is not None:
            return comments
        reviews = FjCliClient._pull_request_reviews_command(path)
        if reviews is not None:
            return reviews
        return FjCliClient._pull_request_view_command(path)

    @staticmethod
    def _pull_request_collection_command(
        path: str,
        params: dict[str, Any],
    ) -> list[str] | None:
        match = re.match(r"/repos/([^/]+/[^/]+)/pulls$", path)
        if not match:
            return None
        repository = match.group(1)
        command = ["fj", "pr", "search", "--repo", repository]
        state = params.get("state")
        if state is not None:
            command.extend(["--state", str(state)])
        page = params.get("page")
        if page is not None:
            command.extend(["--page", str(page)])
        return command

    @staticmethod
    def _pull_request_comments_command(path: str) -> list[str] | None:
        match = re.match(
            r"/repos/([^/]+/[^/]+)/issues/(\d+)/comments$",
            path,
        )
        if not match:
            return None
        repository, number = match.groups()
        return ["fj", "pr", "view", f"{repository}#{number}", "comments"]

    @staticmethod
    def _raise_if_unsupported_get_path(path: str) -> None:
        if path == "/user/repos" or re.match(
            r"/repos/[^/]+/[^/]+/issues/\d+/timeline$",
            path,
        ):
            raise RuntimeError(f"fj CLI does not expose a command for GET {path}")

    @staticmethod
    def _pull_request_reviews_command(path: str) -> list[str] | None:
        match = re.match(
            r"/repos/([^/]+/[^/]+)/pulls/(\d+)/reviews$",
            path,
        )
        if not match:
            return None
        repository, number = match.groups()
        return ["fj", "pr", "review", f"{repository}#{number}", "list"]

    @staticmethod
    def _pull_request_view_command(path: str) -> list[str]:
        match = re.match(r"/repos/([^/]+/[^/]+)/pulls/(\d+)(.*)$", path)
        if not match:
            raise RuntimeError(f"fj CLI does not expose a command for GET {path}")
        repository, number, suffix = match.groups()
        command = ["fj", "pr", "view", f"{repository}#{number}"]
        if suffix == ".diff":
            command.extend(["diff", "--patch"])
        elif suffix:
            raise RuntimeError(f"fj CLI does not expose a command for GET {path}")
        return command
