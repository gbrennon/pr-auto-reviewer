"""Assemble publishable review outcomes from phase evidence."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.exceptions.review_verdict_error import ReviewVerdictError
from pr_auto_reviewer.domain.messages.commands.aggregate_review_findings_command import (
    AggregateReviewFindingsCommand,
)
from pr_auto_reviewer.domain.messages.commands.verify_findings_command import (
    VerifyFindingsCommand,
)
from pr_auto_reviewer.domain.messages.events.findings_aggregated_event import (
    FindingsAggregatedEvent,
)
from pr_auto_reviewer.domain.services.review_finding_factory import ReviewFindingFactory
from pr_auto_reviewer.domain.services.review_finding_sufficiency_policy import (
    ReviewFindingSufficiencyPolicy,
)
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.issue_category import IssueCategory
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity
from pr_auto_reviewer.domain.value_objects.review_execution_context import (
    ReviewExecutionContext,
)
from pr_auto_reviewer.domain.value_objects.review_finding_rejection import (
    ReviewFindingRejection,
)
from pr_auto_reviewer.domain.value_objects.review_plan import ReviewPlan
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict

from .historical_record_merger import HistoricalRecordMerger
from .multi_phase_review_dependencies import MultiPhaseReviewDependencies
from .phase_run_data import PhaseRunData
from .phase_run_outcome import _PhaseRunOutcome


class ReviewOutcomeAssembler:
    """Build a grounded CodeReview and its candidate-loss evidence."""

    def __init__(
        self,
        dependencies: MultiPhaseReviewDependencies,
        merger: HistoricalRecordMerger | None = None,
    ) -> None:
        self._dependencies = dependencies
        self._merger = merger or HistoricalRecordMerger()

    def assemble(
        self,
        data: PhaseRunData,
        context: ReviewExecutionContext,
        plan: ReviewPlan,
    ) -> _PhaseRunOutcome:
        """Assemble and verify the current phase sequence."""
        if not data.items:
            current = self._assemble_no_items(data, context, plan)
            sufficiency = ReviewFindingSufficiencyPolicy.assess(
                current,
                rejections=self._rejections(data),
                coverage_gaps=self._coverage_gaps(data),
            )
            return _PhaseRunOutcome(
                review=self._merge_history(current, context),
                sufficiency=sufficiency,
            )
        aggregate = self._aggregate(data, context)
        review = self._verify(aggregate, context)
        rejections = (
            *self._rejections(data),
            *self._verifier_rejections(aggregate, review),
        )
        sufficiency = ReviewFindingSufficiencyPolicy.assess(
            review,
            rejections=rejections,
            coverage_gaps=self._coverage_gaps(data),
        )
        review = self._merge_history(review, context)
        if (
            review.verdict is ReviewVerdict.APPROVED
            and any(item.is_open_blocking for item in review.items)
        ):
            review = replace(review, verdict=ReviewVerdict.CHANGES_REQUESTED)
        if not review.items:
            raise ReviewVerdictError(
                "Review completed without findings; no publishable review exists."
            )
        self._publish(FindingsAggregatedEvent(code_review=review))
        return _PhaseRunOutcome(review=review, sufficiency=sufficiency)

    def _reported_count(self, data: PhaseRunData) -> int:
        return len(data.items) + sum(
            len(result.rejections) for _, result in data.phase_results
        )

    def _rejections(
        self, data: PhaseRunData
    ) -> tuple[ReviewFindingRejection, ...]:
        return tuple(
            rejection
            for _, result in data.phase_results
            for rejection in result.rejections
        )

    def _coverage_gaps(self, data: PhaseRunData) -> tuple[str, ...]:
        return tuple(
            path
            for _, result in data.phase_results
            for path in result.coverage_gaps
        )

    def _verifier_rejections(self,
        before: CodeReview,
        after: CodeReview,
    ) -> tuple[ReviewFindingRejection, ...]:
        retained = {item.id for item in after.items}
        return tuple(
            ReviewFindingRejection.verifier_refuted(item.id)
            for item in before.items
            if item.id not in retained
        )

    def _assemble_no_items(
        self,
        data: PhaseRunData,
        context: ReviewExecutionContext,
        plan: ReviewPlan,
    ) -> CodeReview:
        """Construct a genuine no-item review from final phase metadata."""
        phase = self._validated_phase(data)
        resolved_verdict = self._no_item_verdict(phase.llm_verdict)
        if not phase.llm_reason.strip() or not phase.llm_summary.strip():
            raise ReviewVerdictError(
                "No-item review results require reason and summary."
            )
        rejected = self._reported_count(data)
        reason, summary = self._no_item_text(phase, rejected, context, plan)
        if any(
            rejection.requires_reexamination
            for rejection in self._rejections(data)
        ) or self._coverage_gaps(data):
            resolved_verdict = ReviewVerdict.CHANGES_REQUESTED
        return CodeReview(
            verdict=resolved_verdict,
            reason=reason,
            summary=summary,
            items=[],
            suggestions=self._suggestions(data, context),
            praise=self._praise(data, context),
            model_used=context.model,
        )

    def _validated_phase(self, data: PhaseRunData) -> Any:
        if data.last_phase_result is None:
            raise ReviewVerdictError("No phase produced a validated review result.")
        return data.last_phase_result

    def _no_item_verdict(self, value: str) -> ReviewVerdict:
        verdict = ReviewVerdict.coerce(value)
        if verdict is ReviewVerdict.APPROVED:
            return ReviewVerdict.APPROVED
        if verdict is ReviewVerdict.CHANGES_REQUESTED:
            return ReviewVerdict.CHANGES_REQUESTED
        raise ReviewVerdictError("No review phase produced a supported verdict.")

    def _no_item_text(self,
        phase: Any,
        rejected: int,
        context: ReviewExecutionContext,
        plan: ReviewPlan,
    ) -> tuple[str, str]:
        if rejected:
            reason = (
                f"The model reported {rejected} finding(s) that did not survive "
                "verification against the source code."
            )
            summary = (
                f"Reviewed {len(plan.phases)} phases over model {context.model}; "
                f"{rejected} reported finding(s) were rejected during source "
                "verification and were not published."
            )
            return reason, summary
        return phase.llm_reason, phase.llm_summary

    def _aggregate(
        self,
        data: PhaseRunData,
        context: ReviewExecutionContext,
    ) -> CodeReview:
        """Dispatch aggregation through the application command bus."""
        return self._dependencies.command_bus.dispatch(
            AggregateReviewFindingsCommand(
                items=list(data.items),
                phase_result=data.last_phase_result,
                suggestions_phase_result=data.suggestions_phase_result,
                model_used=context.model,
                repo_path=context.repo_path,
                changed_files=list(context.changed_files),
            )
        )

    def _verify(self, review: CodeReview, context: ReviewExecutionContext) -> CodeReview:
        """Dispatch verification and rebuild the review when candidates drop."""
        if not review.items:
            return review
        verified = self._dependencies.command_bus.dispatch(
            VerifyFindingsCommand(
                items=review.items,
                repo_path=context.repo_path,
                changed_files=list(context.changed_files),
                base_sha=context.base_sha,
                review_session=context.review_session,
            )
        )
        if verified is None or verified is review.items:
            return review
        return self._rebuild_after_verification(list(verified), review, context.model)

    def _rebuild_after_verification(
        self, verified_items: list[Any], previous: CodeReview, model: str
    ) -> CodeReview:
        """Retain only verified items while preserving explanatory metadata."""
        items = [item for item in verified_items if isinstance(item, ReviewFinding)]
        dropped = len(previous.items) - len(items)
        reason, summary = self._verification_metadata(
            previous, items, dropped
        )
        if not reason.strip() or not summary.strip():
            raise ReviewVerdictError("Verified review reason and summary are required.")
        return CodeReview(
            verdict=self._verification_verdict(
                previous, items, dropped
            ),
            reason=reason,
            summary=summary,
            items=items,
            suggestions=list(previous.suggestions),
            praise=list(previous.praise),
            model_used=model,
        )

    def _verification_metadata(
        self, previous: CodeReview, items: list[ReviewFinding], dropped: int
    ) -> tuple[str, str]:
        if dropped and not items:
            descriptions = "; ".join(
                item.description.strip() for item in previous.items
            )
            reason = (
                "The reported issues did not survive verification against the "
                f"actual source. Reported concerns: {descriptions}"
            )
            summary = (
                "The reported concerns were refuted during source-code "
                "verification and were not published."
            )
            return reason, summary
        if dropped:
            return (
                previous.reason,
                f"{previous.summary} ({dropped} finding(s) dropped during source verification.)",
            )
        return previous.reason, previous.summary

    def _verification_verdict(
        self, previous: CodeReview, items: list[ReviewFinding], dropped: int
    ) -> ReviewVerdict:
        if dropped and not items:
            return ReviewVerdict.CHANGES_REQUESTED
        return previous.verdict

    def _suggestions(
        self, data: PhaseRunData, context: ReviewExecutionContext
    ) -> list[ReviewFinding]:
        suggestion_entries: list[dict[str, str]] = []
        seen_suggestion_keys: set[tuple[str, str]] = set()
        for _, phase_result in data.phase_results:
            for suggestion_entry in phase_result.llm_suggestions:
                suggestion_key = (
                    suggestion_entry.get("file", ""),
                    suggestion_entry.get("description", ""),
                )
                if suggestion_key not in seen_suggestion_keys:
                    seen_suggestion_keys.add(suggestion_key)
                    suggestion_entries.append(suggestion_entry)
        return [
            self._metadata_item(suggestion_entry, context)
            for suggestion_entry in suggestion_entries
        ]

    def _praise(
        self, data: PhaseRunData, context: ReviewExecutionContext
    ) -> list[ReviewFinding]:
        entries: list[dict[str, str]] = []
        for _, result in data.phase_results:
            entries.extend(item for item in result.llm_praise if item not in entries)
        return [self._metadata_item(entry, context) for entry in entries]

    def _metadata_item(self,
        entry: dict[str, str], context: ReviewExecutionContext
    ) -> ReviewFinding:
        path = ReviewFindingFactory._normalize_file_path(
            entry.get("file", ""), context.repo_path, list(context.changed_files),
        ) or ""
        return ReviewFinding(
            severity=ItemSeverity.INFO,
            category=IssueCategory.GENERAL,
            file_path=path,
            description=entry.get("description", ""),
            line=entry.get("line", ""),
            id=entry.get("id", ""),
            current_code=entry.get("current_code", ""),
            suggested_fix=entry.get("suggested_fix", ""),
        )

    def _merge_history(self, review: CodeReview, context: ReviewExecutionContext) -> CodeReview:
        return self._merger.merge(review, context.prior_items, context.prior_suggestions)

    def _publish(self, event: Any) -> None:
        self._dependencies.command_bus.dispatch(event)
