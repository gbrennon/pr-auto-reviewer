"""LocalGitRepository — implements LocalRepositoryPort via git subprocess calls."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
from pathlib import Path

from pr_auto_reviewer.application.ports.outbound.local_repository_port import (
    LocalRepositoryPort,
)
from pr_auto_reviewer.domain.exceptions.repository_fetch_error import (
    RepositoryFetchError,
)
from pr_auto_reviewer.domain.value_objects.clone_protocol import CloneProtocol
from pr_auto_reviewer.domain.value_objects.git_credentials import GitCredentials
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId
from pr_auto_reviewer.infrastructure.client.remote_host_backoff import (
    RemoteHostBackoff,
)

_SYSTEMD_ENVIRONMENT_TIMEOUT_SECONDS = 2

logger = logging.getLogger(__name__)


class LocalGitRepository(LocalRepositoryPort):
    """Operates on a locally-cloned git repository using subprocess git."""

    def __init__(
        self,
        temp_base_dir: Path,
        credentials: GitCredentials | None = None,
        remote_host_backoff: RemoteHostBackoff | None = None,
    ) -> None:
        self._temp_base_dir = temp_base_dir
        self._credentials = credentials
        self._remote_host_backoff = (
            remote_host_backoff
            if remote_host_backoff is not None
            else RemoteHostBackoff()
        )
        self._last_clone_path: Path | None = None
        self._pr_refs: dict[Path, str] = {}

    @property
    def credentials(self) -> GitCredentials | None:
        return self._credentials

    @credentials.setter
    def credentials(self, value: GitCredentials | None) -> None:
        self._credentials = value

    @property
    def last_clone_path(self) -> Path | None:
        return self._last_clone_path

    def _ssh_env(self) -> dict[str, str]:
        env = os.environ.copy()
        if not env.get("SSH_AUTH_SOCK") or not Path(
            env["SSH_AUTH_SOCK"]
        ).is_socket():
            systemd_socket = self._systemd_ssh_auth_sock()
            if systemd_socket is not None:
                env["SSH_AUTH_SOCK"] = systemd_socket
        ssh_opts = "-o BatchMode=yes -o StrictHostKeyChecking=accept-new"
        if self._credentials and self._credentials.protocol == CloneProtocol.SSH:
            ssh_opts = f"{ssh_opts} -l {self._credentials.username}"
        env["GIT_SSH_COMMAND"] = f"ssh {ssh_opts}"
        return env

    @staticmethod
    def _systemd_ssh_auth_sock() -> str | None:
        try:
            result = subprocess.run(
                ["systemctl", "--user", "show-environment"],
                capture_output=True,
                text=True,
                check=False,
                timeout=_SYSTEMD_ENVIRONMENT_TIMEOUT_SECONDS,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        if result.returncode != 0:
            return None
        for line in result.stdout.splitlines():
            if line.startswith("SSH_AUTH_SOCK="):
                value = line.partition("=")[2].strip()
                if value and Path(value).is_socket():
                    return value
                return None
        return None

    def _askpass_script(self) -> Path | None:
        if not (self._credentials and self._credentials.protocol == CloneProtocol.HTTPS):
            return None
        script_path = self._temp_base_dir / "git-askpass.sh"
        if not script_path.exists():
            self._temp_base_dir.mkdir(parents=True, exist_ok=True)
            script_path.write_text(
                "#!/bin/sh\n"
                'case "$1" in\n'
                '*[Uu]sername*) printf "%s\n" "$GIT_CREDENTIAL_USERNAME" ;;\n'
                '*) printf "%s\n" "$GIT_CREDENTIAL_PASSWORD" ;;\n'
                "esac\n"
            )
            script_path.chmod(0o700)
        return script_path

    def _auth_env(self) -> dict[str, str]:
        env = self._ssh_env()
        if self._credentials and self._credentials.protocol == CloneProtocol.HTTPS:
            script_path = self._askpass_script()
            if script_path is not None:
                env["GIT_ASKPASS"] = str(script_path)
                env["GIT_TERMINAL_PROMPT"] = "0"
                env["GIT_CREDENTIAL_USERNAME"] = self._credentials.username
                env["GIT_CREDENTIAL_PASSWORD"] = self._credentials.secret
        return env

    def clone(
        self,
        pr_id: PullRequestId,
        clone_url: str,
        head_sha: str | None = None,
    ) -> Path:
        dir_name = f"{pr_id.repository.replace('/', '_')}_{pr_id.number}"
        dest = self._temp_base_dir / dir_name
        remote_host = RemoteHostBackoff.host_from_url(clone_url)

        if dest.exists():
            logger.info("Repository already cloned at %s, updating fetch", dest)
            self._remote_host_backoff.before_operation(remote_host)
            try:
                self._run_git(dest, "fetch", "--all", "--prune")
            except (RuntimeError, subprocess.TimeoutExpired) as exc:
                self._remote_host_backoff.record_failure(remote_host)
                raise RepositoryFetchError(
                    f"Could not update existing clone at {dest}: {exc}"
                ) from exc
            self._remote_host_backoff.record_success(remote_host)
        else:
            logger.info(
                "Cloning repository from %s into %s (full clone for merge-base)",
                remote_host or "local source",
                dest,
            )
            self._temp_base_dir.mkdir(parents=True, exist_ok=True)
            self._remote_host_backoff.before_operation(remote_host)
            try:
                subprocess.run(
                    ["git", "clone", clone_url, str(dest)],
                    capture_output=True,
                    text=True,
                    errors="replace",
                    check=True,
                    timeout=300,
                    env=self._auth_env(),
                )
            except Exception as exc:
                self._remote_host_backoff.record_failure(remote_host)
                detail = (
                    exc.stderr.strip()
                    if isinstance(exc, subprocess.CalledProcessError)
                    else str(exc)
                )
                logger.error(
                    "git clone failed for %s: %s", remote_host or "local source", detail,
                )
                raise RepositoryFetchError(
                    f"git clone {remote_host or 'local source'} failed: {detail}"
                ) from exc
            self._remote_host_backoff.record_success(remote_host)

        self._pr_refs.pop(dest, None)
        pr_ref = f"pull/{pr_id.number}/head"
        pr_branch = f"pr-{pr_id.number}"
        self._remote_host_backoff.before_operation(remote_host)
        try:
            self._run_git(
                dest,
                "fetch",
                "origin",
                "+" + pr_ref + f":{pr_branch}",
            )
        except subprocess.TimeoutExpired:
            self._remote_host_backoff.record_failure(remote_host)
            logger.warning(
                "Could not fetch PR ref %s — PR may be from a fork. "
                "Preparing the requested head SHA.",
                pr_ref,
            )
            if head_sha is not None:
                self._activate_requested_head(dest, head_sha)
        except RuntimeError:
            logger.warning(
                "Could not fetch PR ref %s — PR may be from a fork. "
                "Preparing the requested head SHA.",
                pr_ref,
            )
            if head_sha is not None:
                self._activate_requested_head(dest, head_sha)
        else:
            self._remote_host_backoff.record_success(remote_host)
            if head_sha is None:
                self._pr_refs[dest] = pr_branch
                try:
                    self._run_git(dest, "checkout", pr_branch)
                except RuntimeError:
                    logger.warning(
                        "Could not checkout PR ref %s.",
                        pr_ref,
                    )
                    self._pr_refs.pop(dest, None)
            else:
                self._activate_requested_head(dest, head_sha)
        self._last_clone_path = dest
        return dest

    def _activate_requested_head(self, repo_path: Path, head_sha: str) -> None:
        try:
            self._run_git(repo_path, "checkout", "--detach", head_sha)
        except RuntimeError as exc:
            raise RepositoryFetchError(
                f"Could not checkout requested PR head {head_sha}: {exc}"
            ) from exc
        self._pr_refs[repo_path] = head_sha

    def remove(self, repo_path: Path) -> None:
        self._pr_refs.pop(repo_path, None)
        if repo_path.exists():
            logger.info("Removing cloned repository at %s", repo_path)
            shutil.rmtree(repo_path)
        if self._last_clone_path == repo_path:
            self._last_clone_path = None

    def compute_diff(
        self, repo_path: Path, base_sha: str, head_sha: str,
    ) -> str:
        return self._run_git(repo_path, "diff", f"{base_sha}..{head_sha}")

    def commit_messages(
        self, repo_path: Path, base_sha: str, head_sha: str,
    ) -> list[str]:
        output = self._run_git(
            repo_path,
            "log",
            f"{base_sha}..{head_sha}",
            "--format=%s",
        )
        return [
            line.strip()
            for line in output.split("\n")
            if line.strip()
        ]

    def read_file(self, repo_path: Path, file_path: str, ref: str = "HEAD") -> str:
        effective_ref = self._resolve_ref(repo_path, ref)
        raw = self._run_git_bytes(
            repo_path, "show", f"{effective_ref}:{file_path}",
        )
        if b"\x00" in raw[:8192]:
            raise RuntimeError(
                f"Binary file cannot be read as text: {file_path}"
            )
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise RuntimeError(
                f"Binary or non-UTF-8 file cannot be read as text: {file_path}"
            ) from exc

    def list_tree(self, repo_path: Path, ref: str = "HEAD") -> list[str]:
        effective_ref = self._resolve_ref(repo_path, ref)
        output = self._run_git(repo_path, "ls-tree", "-r", "--name-only", effective_ref)
        return [line for line in output.splitlines() if line.strip()]

    def _resolve_ref(self, repo_path: Path, ref: str) -> str:
        effective_ref = self._pr_refs.get(repo_path, ref) if ref == "HEAD" else ref
        if ref == "HEAD":
            return effective_ref

        try:
            self._run_git(repo_path, "rev-parse", "--verify", effective_ref)
        except RuntimeError as exc:
            remote_ref = self._remote_tracking_ref(effective_ref)
            if remote_ref is None:
                raise
            try:
                self._run_git(repo_path, "rev-parse", "--verify", remote_ref)
            except RuntimeError:
                raise exc
            return remote_ref
        return effective_ref

    @staticmethod
    def _remote_tracking_ref(ref: str) -> str | None:
        if ref.startswith(("origin/", "refs/")):
            return None
        return f"origin/{ref}"

    def resolve_base_sha(self, repo_path: Path, pr_number: int) -> str:
        """Determine the merge-base for a PR using the default branch.

        Uses origin/HEAD (the default branch) as the base and computes
        the merge-base with the fetched PR head ref. Falls back to
        origin/HEAD itself if no common ancestor is found.
        """
        head_ref = f"pr-{pr_number}"
        try:
            return self._run_git(
                repo_path,
                "merge-base",
                "origin/HEAD",
                head_ref,
            ).strip()
        except RuntimeError:
            logger.warning(
                "Could not compute merge-base with origin/HEAD. "
                "Using origin/HEAD as base."
            )
            return self._run_git(
                repo_path,
                "rev-parse",
                "origin/HEAD",
            ).strip()

    def _run_git_bytes(
        self,
        repo_path: Path,
        *args: str,
        timeout: int = 120,
    ) -> bytes:
        cmd = ["git", "-C", str(repo_path), *args]
        logger.debug("Running git: %s", " ".join(cmd))
        result = subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout,
            env=self._auth_env(),
            check=False,
        )
        if result.returncode != 0:
            stderr = result.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(
                f"git {' '.join(args)} failed: {stderr}"
            )
        return result.stdout

    def _run_git(
        self,
        repo_path: Path,
        *args: str,
        timeout: int = 120,
    ) -> str:
        raw = self._run_git_bytes(repo_path, *args, timeout=timeout)
        return raw.decode("utf-8", errors="replace")
