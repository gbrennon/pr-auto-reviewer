"""Processor that extracts review-publication logic from platform adapters.

Pulls verdict mapping, item filtering, body formatting, and the
COMMENT-vs-formal decision into a single place so Forgejo and GitHub
publishers only carry platform-specific API details."""

from dataclasses import dataclass

from pr_auto_reviewer.application.ports.outbound.verdict_event_mapper_port import (
    VerdictEventMapperPort,
)
from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId
from pr_auto_reviewer.domain.value_objects.review_finding_status import (
    ReviewFindingStatus,
)
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict
from pr_auto_reviewer.infrastructure.review_publishers.reason_factory import (
    ReasonFactory,
)
from pr_auto_reviewer.infrastructure.review_publishers.review_body_renderer import (
    ReviewBodyRenderer,
)

__all__ = ['CodeReview', 'PullRequestId', 'ReasonFactory', 'ReviewBodyRenderer', 'ReviewFinding', 'ReviewFindingStatus', 'ReviewVerdict', 'VerdictEventMapperPort', 'dataclass']
