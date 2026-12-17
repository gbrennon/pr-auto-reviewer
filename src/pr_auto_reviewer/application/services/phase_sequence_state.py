"""Mutable state used only while one phase sequence is running."""

from __future__ import annotations

import json

from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.review_checkpoint import ReviewCheckpoint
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

    def restore(self, checkpoint: ReviewCheckpoint | None) -> None:
        """Restore completed phases and findings from a persisted checkpoint."""
        if checkpoint is None:
            return
        restored_findings = list(checkpoint.completed_findings)
        for sequence_checkpoint in checkpoint.completed_phase_results:
            self.phase_results.update(
                {
                    phase.phase_id: result
                    for phase, result in zip(
                        self.plan.phases,
                        sequence_checkpoint.completed_phase_results,
                        strict=False,
                    )
                }
            )
            restored_findings.extend(sequence_checkpoint.completed_findings)
            if sequence_checkpoint.next_phase_brief:
                self.next_brief = sequence_checkpoint.next_phase_brief
        seen_findings: set[tuple[str, str]] = set()
        for item in restored_findings:
            key = (item.file_path or "", item.description)
            if key in seen_findings:
                continue
            seen_findings.add(key)
            self.items.append(item)
        if self.phase_results:
            self.last_phase_result = next(reversed(self.phase_results.values()))
        if checkpoint.next_phase_brief:
            self.next_brief = checkpoint.next_phase_brief
        self.previous_findings = json.dumps(
            [
                {
                    "id": item.id,
                    "file": item.file_path,
                    "description": item.description,
                }
                for item in (
                    *self.context.prior_items,
                    *self.context.prior_suggestions,
                    *self.items,
                )
            ],
            indent=2,
        )
