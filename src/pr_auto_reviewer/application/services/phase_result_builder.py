"""Build validated phase results from parsed conversation verdicts."""

from __future__ import annotations

from typing import Any

from pr_auto_reviewer.application.dtos.agent_conversation_phase_result_evidence import (
    PhaseResultEvidence,
)
from pr_auto_reviewer.application.dtos.phase_result_data import (
    PhaseResultData,
)
from pr_auto_reviewer.application.services.agent_conversation_citation_grounder import (
    CitationGrounder,
)
from pr_auto_reviewer.domain.exceptions.review_verdict_error import ReviewVerdictError
from pr_auto_reviewer.domain.ports.logger_port import LoggerPort
from pr_auto_reviewer.domain.services.review_finding_factory import ReviewFindingFactory
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.review_finding_rejection import (
    ReviewFindingRejection,
)
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict
from pr_auto_reviewer.domain.value_objects.turn_parse_result import TurnParseResult


class PhaseResultBuilder:
    """Validate verdict metadata and construct an immutable phase result."""

    def __init__(
        self,
        citation_grounder: CitationGrounder,
        logger: LoggerPort,
    ) -> None:
        self._citation_grounder = citation_grounder
        self._item_factory = ReviewFindingFactory(logger=logger)

    def build(
        self,
        parsed: TurnParseResult,
        evidence: PhaseResultEvidence,
        existing_ids: frozenset[str],
    ) -> PhaseResult:
        """Build a phase result while preserving rejected-item evidence."""
        values = self._validate_metadata(parsed, evidence)
        raw_items, verdict, reason, summary, raw_suggestions, raw_praise = values
        rejections: list[ReviewFindingRejection] = []
        review_findings, skip_reasons = self._item_factory.create(
            raw_items,
            evidence.repo_path,
            evidence.changed_files,
            existing_ids=existing_ids,
            rejection_sink=rejections,
        )
        suggestions = [dict(item) for item in raw_suggestions]
        for suggestion in suggestions:
            if not str(suggestion.get("file", "")).strip():
                suggestion["file"] = self._citation_grounder.find_mentioned_file(
                    str(suggestion.get("description", "")),
                    evidence.changed_files,
                )
        data = PhaseResultData(
            rejections=tuple(rejections),
            items=review_findings,
            skip_reasons=skip_reasons,
            verdict=verdict,
            reason=reason,
            summary=summary,
            suggestions=self._citation_grounder.ground(
                suggestions,
                "suggestion",
                evidence.repo_path,
                evidence.changed_files,
            ),
            praise=self._citation_grounder.ground(
                [dict(item) for item in raw_praise],
                "praise",
                evidence.repo_path,
                evidence.changed_files,
            ),
            evidence=evidence,
        )
        return self.assemble(data)

    def assemble(self, data: PhaseResultData) -> PhaseResult:
        """Assemble validated fields into the domain phase-result value."""
        evidence = data.evidence
        return PhaseResult(
            items=data.items,
            llm_verdict=data.verdict.value,
            llm_reason=data.reason,
            llm_summary=data.summary,
            llm_suggestions=data.suggestions,
            llm_praise=data.praise,
            turn_count=evidence.turn_count,
            read_file_calls=evidence.read_file_calls,
            read_file_paths=evidence.read_file_paths,
            run_snippet_calls=evidence.run_snippet_calls,
            tool_actions=evidence.tool_actions,
            unread_changed_files=evidence.unread_changed_files,
            skip_reasons=data.skip_reasons,
            rejections=data.rejections,
            coverage_gaps=tuple(evidence.unread_changed_files),
        )

    def build_legacy(
        self,
        parsed: TurnParseResult,
        repo_path: Any,
        changed_files: list[str],
        **values: Any,
    ) -> PhaseResult:
        """Build a result from the former private helper's keyword shape."""
        evidence = PhaseResultEvidence(
            repo_path=repo_path,
            changed_files=changed_files,
            turn_count=values.get("turn_count", 0),
            read_file_calls=values.get("read_file_calls", 0),
            read_file_paths=values.get("read_file_paths", ()),
            run_snippet_calls=values.get("run_snippet_calls", 0),
            tool_actions=values.get("tool_actions", ()),
            unread_changed_files=values.get("unread_changed_files", ()),
            accumulated_praise=tuple(values.get("accumulated_praise") or ()),
            accumulated_suggestions=tuple(
                values.get("accumulated_suggestions") or ()
            ),
        )
        return self.build(parsed, evidence, values.get("existing_ids", frozenset()))

    def merge_items(
        self,
        existing: list[dict[str, Any]],
        additions: list[dict[str, Any]] | None,
    ) -> list[dict[str, Any]]:
        """Merge metadata entries while retaining first-seen order."""
        return [
            *existing,
            *(item for item in additions or [] if item not in existing),
        ]

    def required_text(self, value: Any, name: str) -> str:
        """Return a non-empty metadata string or raise the verdict error."""
        if not isinstance(value, str):
            raise ReviewVerdictError(f"Phase {name} must be text.")
        if not value.strip():
            raise ReviewVerdictError(f"Phase {name} is required.")
        return value

    def _validate_metadata(
        self,
        parsed: TurnParseResult,
        evidence: PhaseResultEvidence,
    ) -> tuple[
        list[dict[str, Any]],
        ReviewVerdict,
        str,
        str,
        list[dict[str, Any]],
        list[dict[str, Any]],
    ]:
        """Validate verdict fields and required metadata collections."""
        raw_items = parsed.raw_items
        metadata = parsed.metadata
        if not isinstance(raw_items, list) or not isinstance(metadata, dict):
            raise ReviewVerdictError("Phase verdict metadata is incomplete.")
        verdict, reason, summary = self._validate_header(metadata)
        raw_suggestions = self._collection(
            metadata, "suggestions", evidence.accumulated_suggestions,
        )
        raw_praise = self._collection(
            metadata, "praise", evidence.accumulated_praise,
        )
        if not isinstance(raw_suggestions, list) or not isinstance(raw_praise, list):
            raise ReviewVerdictError("Phase collections must be lists.")
        return raw_items, verdict, reason, summary, raw_suggestions, raw_praise

    def _validate_header(
        self,
        metadata: dict[str, Any],
    ) -> tuple[ReviewVerdict, str, str]:
        """Validate verdict, reason, and summary fields."""
        verdict = ReviewVerdict.coerce(metadata.get("verdict"))
        if verdict is None:
            raise ReviewVerdictError("Phase verdict is missing or unsupported.")
        if verdict not in (
            ReviewVerdict.APPROVED,
            ReviewVerdict.CHANGES_REQUESTED,
        ):
            raise ReviewVerdictError("Phase verdict is missing or unsupported.")
        reason = self.required_text(metadata.get("reason"), "reason")
        summary = self.required_text(metadata.get("summary"), "summary")
        return verdict, reason, summary

    def _collection(
        self,
        metadata: dict[str, Any],
        key: str,
        accumulated: tuple[dict[str, Any], ...],
    ) -> list[Any]:
        """Return required collection merged with earlier turn metadata."""
        if key in metadata:
            return self.merge_items(list(accumulated), metadata[key])
        if accumulated:
            return list(accumulated)
        raise ReviewVerdictError(f"Phase {key} are required.")
