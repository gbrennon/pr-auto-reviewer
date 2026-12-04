"""Mutable state used only while one phase sequence is running."""

from __future__ import annotations

import json

from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.review_execution_context import (
    ReviewExecutionContext,
)
from pr_auto_reviewer.domain.value_objects.review_plan import ReviewPlan


class PhaseSequenceState:
    """Carry phase accumulation without widening runner method interfaces."""

    def __init__(
        self,
        plan: ReviewPlan,
        context: ReviewExecutionContext,
        initial_feedback: str = "",
        started: list[int] | None = None,
    ) -> None:
        self.plan = plan
        self.context = context
        self.initial_feedback = initial_feedback
        self.items: list[ReviewFinding] = []
        self.phase_results: dict[str, PhaseResult] = {}
        self.last_phase_result: PhaseResult | None = None
        self.suggestions_phase_result: PhaseResult | None = None
        self.previous_findings = json.dumps(
            [
                {"id": item.id, "file": item.file_path, "description": item.description}
                for item in (*context.prior_items, *context.prior_suggestions)
            ],
            indent=2,
        )
        self.next_brief = ""
        self.started = started if started is not None else [0]
