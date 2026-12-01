"""FindingAggregatorService — deduplicate and merge review findings across phases."""

from __future__ import annotations

from pathlib import Path

from pr_auto_reviewer.application.dtos.requests.aggregate_review_findings_request import (
    AggregateReviewFindingsRequest,
)
from pr_auto_reviewer.application.dtos.responses.aggregate_review_findings_response import (
    AggregateReviewFindingsResponse,
)
from pr_auto_reviewer.application.ports.inbound.aggregate_review_findings_port import (
    AggregateReviewFindingsPort,
)
from pr_auto_reviewer.application.ports.outbound.reason_factory_port import (
    ReasonFactoryPort,
)
from pr_auto_reviewer.application.services.code_review_payload_codec import (
    CodeReviewPayloadCodec,
)
from pr_auto_reviewer.application.services.finding_deduplicator_service import (
    FindingDeduplicatorService,
)
from pr_auto_reviewer.application.services.phase_result_payload_codec import (
    PhaseResultPayloadCodec,
)
from pr_auto_reviewer.application.services.review_item_payload_codec import (
    ReviewItemPayloadCodec,
)
from pr_auto_reviewer.domain.entities.review_item import ReviewItem
from pr_auto_reviewer.domain.exceptions.review_verdict_error import (
    ReviewVerdictError,
)
from pr_auto_reviewer.domain.services.review_item_factory import ReviewItemFactory
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.issue_category import IssueCategory
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.review_verdict import (
    ReviewVerdict,
)


class FindingAggregatorService(AggregateReviewFindingsPort):
    """Deduplicate and merge review items across phases into a CodeReview.

    Pure domain logic — no I/O dependencies.
    """

    def __init__(
        self,
        reason_factory: ReasonFactoryPort,
        deduplicator: FindingDeduplicatorService | None = None,
    ) -> None:
        self._reason_factory = reason_factory
        self._deduplicator = deduplicator or FindingDeduplicatorService()

    def execute(
        self, request: AggregateReviewFindingsRequest
    ) -> AggregateReviewFindingsResponse:
        """Deduplicate request items and return a primitive review payload."""
        items = [
            ReviewItemPayloadCodec.from_payload(payload)
            for payload in request.items
        ]
        review = self._merge(
            items,
            PhaseResultPayloadCodec.from_payload(request.phase_result),
            PhaseResultPayloadCodec.from_payload(request.suggestions_phase_result),
            request,
        )
        return AggregateReviewFindingsResponse(
            review=CodeReviewPayloadCodec.to_payload(review)
        )

    def _normalize_citation_path(
        self,
        file_path: str,
        repo_path: Path | None,
        changed_files: list[str] | None,
        *,
        drop_unmapped: bool,
    ) -> str | None:
        """Normalize a citation path or apply the invalid-citation policy."""
        normalized = ReviewItemFactory._normalize_file_path(
            file_path, repo_path, changed_files,
        )
        if normalized is not None:
            return normalized
        return None if drop_unmapped else ""


    def _merge(
        self,
        items: list[ReviewItem],
        phase_result: PhaseResult | None,
        suggestions_phase_result: PhaseResult | None,
        request: AggregateReviewFindingsRequest,
    ) -> CodeReview:
        """Deduplicate items and build a validated ``CodeReview``."""
        phase, verdict, reason, summary = self._validate_phase_result(
            phase_result,
        )
        repo_path = (
            Path(request.repo_path) if request.repo_path is not None else None
        )
        changed_files = (
            list(request.changed_files)
            if request.changed_files is not None
            else None
        )
        merged = self._deduplicator.deduplicate(items)
        suggestion_source = suggestions_phase_result or phase
        suggestions = self._build_suggestions(
            suggestion_source, repo_path, changed_files,
        )
        praise_source = suggestions_phase_result or phase
        praise = self._build_praise(
            phase, praise_source, repo_path, changed_files,
        )
        return CodeReview(
            verdict=verdict,
            reason=reason,
            summary=summary,
            items=merged,
            suggestions=suggestions,
            praise=praise,
            model_used=request.model_used,
        )

    def _validate_phase_result(
        self,
        phase_result: PhaseResult | None,
    ) -> tuple[PhaseResult, ReviewVerdict, str, str]:
        if phase_result is None:
            raise ReviewVerdictError(
                "A validated phase result is required for aggregation."
            )
        verdict = self._validate_verdict(phase_result.llm_verdict)
        self._validate_text(phase_result.llm_reason)
        self._validate_text(phase_result.llm_summary)
        self._validate_collections(
            phase_result.llm_suggestions,
            phase_result.llm_praise,
        )
        return (
            phase_result,
            verdict,
            phase_result.llm_reason,
            phase_result.llm_summary,
        )

    @staticmethod
    def _validate_verdict(raw_verdict: str | None) -> ReviewVerdict:
        verdict = ReviewVerdict.coerce(raw_verdict)
        if verdict is None or verdict not in (
            ReviewVerdict.APPROVED,
            ReviewVerdict.CHANGES_REQUESTED,
        ):
            raise ReviewVerdictError("Phase verdict is missing or unsupported.")
        return verdict

    @staticmethod
    def _validate_text(value: object) -> None:
        if not isinstance(value, str) or not value.strip():
            raise ReviewVerdictError(
                "Phase reason and summary are required for aggregation."
            )

    @staticmethod
    def _validate_collections(
        suggestions: object,
        praise: object,
    ) -> None:
        if not isinstance(suggestions, list) or not isinstance(praise, list):
            raise ReviewVerdictError("Phase collections must be lists.")

    def _build_suggestions(
        self,
        source: PhaseResult,
        repo_path: Path | None,
        changed_files: list[str] | None,
    ) -> list[ReviewItem]:
        return [
            self._suggestion_item(suggestion, repo_path, changed_files)
            for suggestion in source.llm_suggestions
        ]

    def _suggestion_item(
        self,
        suggestion: dict[str, str],
        repo_path: Path | None,
        changed_files: list[str] | None,
    ) -> ReviewItem:
        normalized_path = self._normalize_citation_path(
            suggestion.get("file", ""),
            repo_path,
            changed_files,
            drop_unmapped=False,
        )
        return ReviewItem(
            severity=ItemSeverity.INFO,
            category=IssueCategory.GENERAL,
            file_path=normalized_path or "",
            description=suggestion.get("description", ""),
            line=suggestion.get("line", ""),
            id=suggestion.get("id", "") or ReviewItemFactory.generate_id(),
            current_code=suggestion.get("current_code", ""),
            suggested_fix=suggestion.get("suggested_fix", ""),
        )

    def _build_praise(
        self,
        phase: PhaseResult,
        source: PhaseResult,
        repo_path: Path | None,
        changed_files: list[str] | None,
    ) -> list[ReviewItem]:
        praise: list[ReviewItem] = []
        for entry in self._praise_entries(phase, source):
            item = self._praise_item(entry, repo_path, changed_files)
            if item is not None:
                praise.append(item)
        return praise

    @staticmethod
    def _praise_entries(
        phase: PhaseResult,
        source: PhaseResult,
    ) -> list[dict[str, str]]:
        entries = list(source.llm_praise)
        if phase is source:
            return entries
        for entry in phase.llm_praise:
            if entry not in entries:
                entries.append(entry)
        return entries

    def _praise_item(
        self,
        entry: dict[str, str],
        repo_path: Path | None,
        changed_files: list[str] | None,
    ) -> ReviewItem | None:
        normalized_path = self._normalize_citation_path(
            entry.get("file", ""),
            repo_path,
            changed_files,
            drop_unmapped=True,
        )
        if normalized_path is None:
            return None
        return ReviewItem(
            severity=ItemSeverity.INFO,
            category=IssueCategory.GENERAL,
            file_path=normalized_path,
            description=entry.get("description", ""),
            line="",
            id=entry.get("id", "") or ReviewItemFactory.generate_id(),
            current_code="",
            suggested_fix="",
        )

