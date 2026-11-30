"""LocalChangesetFetcher — implements ChangesetFetcherPort using a local git clone."""

from __future__ import annotations

import logging
from dataclasses import replace

from pr_auto_reviewer.application.ports.outbound.changeset_fetcher_port import (
    ChangesetFetcherPort,
)
from pr_auto_reviewer.application.ports.outbound.clone_url_resolver_port import (
    CloneUrlResolverPort,
)
from pr_auto_reviewer.application.ports.outbound.local_repository_port import (
    LocalRepositoryPort,
)
from pr_auto_reviewer.domain.value_objects.commit_sha import CommitSha
from pr_auto_reviewer.domain.value_objects.pull_request_diff import PullRequestDiff
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId

logger = logging.getLogger(__name__)


class LocalChangesetFetcher(ChangesetFetcherPort):
    """Fetches PR changesets from a locally-cloned git repository."""

    def __init__(
        self,
        local_repository: LocalRepositoryPort,
        url_resolver: CloneUrlResolverPort,
    ) -> None:
        self._local_repo = local_repository
        self._url_resolver = url_resolver

    def fetch(self, pr_id: PullRequestId, sha: CommitSha) -> PullRequestDiff:
        clone_url = self._url_resolver.resolve(pr_id.repository)
        logger.info(
            "LocalChangesetFetcher cloning %s for PR %s",
            clone_url, pr_id,
        )

        repo_path = self._local_repo.clone(
            pr_id,
            clone_url,
            head_sha=str(sha),
        )
        pr_head_ref = str(sha)
        base_sha = self._local_repo.resolve_base_sha(repo_path, pr_id.number)

        logger.debug(
            "Using clone at %s (base=%s, head=%s)",
            repo_path, base_sha, pr_head_ref,
        )

        raw_diff = self._local_repo.compute_diff(
            repo_path, base_sha, pr_head_ref,
        )

        commit_messages = self._local_repo.commit_messages(
            repo_path, base_sha, pr_head_ref,
        )

        diff = PullRequestDiff(
            pr_id=pr_id,
            head_sha=sha,
            base_sha=CommitSha(base_sha),
            diff_content=raw_diff,
            commit_messages=commit_messages,
            clone_path=repo_path,
        )

        file_contents: dict[str, str] = {}
        for file_path in diff.changed_paths:
            try:
                file_contents[file_path] = self._local_repo.read_file(
                    repo_path, file_path, ref=pr_head_ref,
                )
            except (RuntimeError, UnicodeDecodeError):
                logger.warning(
                    "Could not read file %s at ref %s", file_path, pr_head_ref,
                )

        return replace(diff, file_contents=file_contents)
