"""Immutable data produced by review preparation."""

from __future__ import annotations

from dataclasses import dataclass

from pr_auto_reviewer.domain.entities.pull_request import PullRequest
from pr_auto_reviewer.domain.fragments.entities.composed_prompt import ComposedPrompt
from pr_auto_reviewer.domain.value_objects.pull_request_diff import PullRequestDiff
from pr_auto_reviewer.domain.value_objects.review_audit_result import ReviewAuditResult


@dataclass(frozen=True)
class PreparedReview:
    """Capture immutable preparation results for the execution coordinator."""

    pull_request: PullRequest
    eligible: bool
    started_at: float
    diff: PullRequestDiff | None = None
    audit_result: ReviewAuditResult | None = None
    composed: ComposedPrompt | None = None
    review_contains_audit: bool = False
