"""Validated fields assembled into one phase result."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.value_objects.review_finding_rejection import (
    ReviewFindingRejection,
)
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict

from .agent_conversation_phase_result_evidence import PhaseResultEvidence


@dataclass(frozen=True)
class PhaseResultData:
    """Validated review fields plus factory rejection evidence."""

    items: list[ReviewFinding]
    skip_reasons: list[str]
    verdict: ReviewVerdict
    reason: str
    summary: str
    suggestions: list[dict[str, Any]]
    praise: list[dict[str, Any]]
    evidence: PhaseResultEvidence
    rejections: tuple[ReviewFindingRejection, ...] = ()
