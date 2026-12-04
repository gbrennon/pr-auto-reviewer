"""Shared helpers, fixtures, and imports for the split test modules."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import requests as req

from pr_auto_reviewer.application.dtos.requests.review_pull_request_request import (
    ReviewPullRequestRequest,
)
from pr_auto_reviewer.application.services.review_pull_request_service import (
    ReviewPullRequestDependencies,
    ReviewPullRequestService,
)
from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.exceptions.llm_unavailable_error import (
    LlmUnavailableError,
)
from pr_auto_reviewer.domain.fragments.entities.composed_prompt import ComposedPrompt
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.commit_sha import CommitSha
from pr_auto_reviewer.domain.value_objects.issue_category import IssueCategory
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity
from pr_auto_reviewer.domain.value_objects.pull_request_diff import PullRequestDiff
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict
from tests.fakes import (
    FakeChangesetFetcher,
    FakeLlmReview,
    FakeReviewContextFactory,
    FakeReviewPublisher,
)
from tests.fakes.fake_pull_request_repository import FakePullRequestRepository

FIXTURES = next(p for p in Path(__file__).resolve().parents if p.name == "tests") / "fixtures"


def _load_fixture(relative: str) -> str:
    return (FIXTURES / relative).read_text()

def _request(
    pr_id: PullRequestId,
    head_sha: CommitSha,
    title: str,
) -> ReviewPullRequestRequest:
    return ReviewPullRequestRequest(
        repository=pr_id.repository,
        pull_request_number=pr_id.number,
        head_sha=head_sha.value,
        title=title,
    )

__all__ = ['FIXTURES', 'CodeReview', 'CommitSha', 'ComposedPrompt', 'FakeChangesetFetcher', 'FakeLlmReview', 'FakePullRequestRepository', 'FakeReviewContextFactory', 'FakeReviewPublisher', 'IssueCategory', 'ItemSeverity', 'LlmUnavailableError', 'MagicMock', 'Path', 'PullRequestDiff', 'PullRequestId', 'ReviewFinding', 'ReviewPullRequestDependencies', 'ReviewPullRequestRequest', 'ReviewPullRequestService', 'ReviewVerdict', '_load_fixture', '_request', 'annotations', 'json', 'pytest', 'req']
