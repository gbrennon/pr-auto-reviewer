"""RemediationAuditService — prove prior findings resolved or keep them open."""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from typing import Any

from pr_auto_reviewer.application.ports.inbound.audit_remediation_port import (
    AuditRemediationPort,
)
from pr_auto_reviewer.application.ports.outbound.audit_transcript_runner_port import (
    AuditTranscriptRunner,
)
from pr_auto_reviewer.application.ports.outbound.command_bus_port import (
    CommandBusPort,
)
from pr_auto_reviewer.application.services.pr_identifier_service import (
    PRIdentifierService,
)
from pr_auto_reviewer.application.services.snippet_matcher import SnippetMatcher
from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.messages.commands.audit_remediation_command import (
    AuditRemediationCommand,
)
from pr_auto_reviewer.domain.messages.events.agent_exchange_event import (
    AgentExchangeEvent,
)
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.review_audit_result import (
    ReviewAuditResult,
)
from pr_auto_reviewer.domain.value_objects.review_finding_lifecycle import (
    ReviewFindingLifecycle,
)
from pr_auto_reviewer.domain.value_objects.review_finding_status import (
    ReviewFindingStatus,
)
from pr_auto_reviewer.domain.value_objects.sub_agent_role import SubAgentRole


class RemediationAuditService(AuditRemediationPort):
    """Audit every historical item and suggestion against updated code.

    Active records remain open unless the auditor returns a resolved status
    with non-empty proof reasoning. Resolved and dismissed records are
    terminal and are never reopened by a later audit.
    """

    def __init__(
        self,
        transcript_runner: AuditTranscriptRunner,
        audit_prompt: str,
        command_bus: CommandBusPort | None = None,
    ) -> None:
        self._transcript_runner = transcript_runner
        self._audit_prompt = audit_prompt
        self._command_bus = command_bus
        self._snippet_matcher = SnippetMatcher()

    def execute(self, command: AuditRemediationCommand) -> ReviewAuditResult:
        """Audit all historical records and return their lifecycle projection."""
        return self._run_audit(command)

    def _run_audit(self, command: AuditRemediationCommand) -> ReviewAuditResult:
        items = list(command.prior_items)
        suggestions = list(command.prior_suggestions)
        if not self._has_records(items, suggestions):
            return self._empty_audit_result(command)

        lifecycle_by_id = self._lifecycle_index(command.prior_lifecycles)
        current_sha = self._audit_sha(command)
        context: dict[str, Any] = {
            "command": command,
            "items": items,
            "suggestions": suggestions,
            "lifecycles": lifecycle_by_id,
            "current_sha": current_sha,
        }
        findings_text = self._format_findings(items, {
            "repo_path": command.repo_path,
            "suggestions": suggestions,
            "lifecycles": lifecycle_by_id,
            "current_sha": current_sha,
        })
        prompt = self._audit_prompt.replace("{findings}", findings_text)
        results, transcript = self._transcript_runner.run(
            system_prompt=prompt,
            repo_path=command.repo_path,
            changed_files=command.changed_files,
            base_sha=command.base_sha,
        )
        self._publish_exchange(
            command.repo_path, command.review_session, prompt, transcript,
        )
        context["results"] = results
        return self._complete_audit(context)

    def _complete_audit(self, context: dict[str, Any]) -> ReviewAuditResult:
        command = context["command"]
        normalized_results = self._normalized_results(context["results"])
        record_context = {
            "results": normalized_results,
            "has_result_ids": any(
                self._result_id(result) for result in normalized_results
            ),
            "historical_ids": {
                item.id
                for item in (*context["items"], *context["suggestions"])
                if item.id
            },
            "lifecycle_by_id": context["lifecycles"],
            "audit_context": {
                "audit_sha": context["current_sha"],
                "repo_path": command.repo_path,
            },
        }
        audited_items = self._audit_records(
            context["items"],
            "item",
            len(context["items"]),
            record_context,
        )
        audited_suggestions = self._audit_records(
            context["suggestions"],
            "suggestion",
            len(context["items"]),
            record_context,
        )
        lifecycles = audited_items[1] + audited_suggestions[1]
        seen_ids = audited_items[2] | audited_suggestions[2]
        lifecycles.extend(
            lifecycle
            for lifecycle in command.prior_lifecycles
            if lifecycle.item_id not in seen_ids
        )
        return ReviewAuditResult(
            items=tuple(audited_items[0]),
            suggestions=tuple(audited_suggestions[0]),
            lifecycles=tuple(lifecycles),
            audit_sha=context["current_sha"],
        )

    def _empty_audit_result(
        self, command: AuditRemediationCommand,
    ) -> ReviewAuditResult:
        return ReviewAuditResult(
            items=(),
            suggestions=(),
            lifecycles=tuple(command.prior_lifecycles),
        )

    def _has_records(
        self, items: list[ReviewFinding], suggestions: list[ReviewFinding],
    ) -> bool:
        return bool(items or suggestions)

    def _lifecycle_index(
        self, lifecycles: tuple[ReviewFindingLifecycle, ...],
    ) -> dict[str, ReviewFindingLifecycle]:
        return {
            lifecycle.item_id: lifecycle
            for lifecycle in lifecycles
            if lifecycle.item_id
        }

    def _audit_sha(self, command: AuditRemediationCommand) -> str:
        return command.current_sha or command.base_sha

    def _audit_records(
        self,
        records: list[ReviewFinding],
        record_type: str,
        item_count: int,
        context: dict[str, Any],
    ) -> tuple[list[ReviewFinding], list[ReviewFindingLifecycle], set[str]]:
        audited: list[ReviewFinding] = []
        lifecycles: list[ReviewFindingLifecycle] = []
        seen_ids: set[str] = set()
        matching_context = {
            "results": context["results"],
            "has_result_ids": context["has_result_ids"],
            "item_count": item_count,
            "record_type": record_type,
        }
        for index, item in enumerate(records):
            result = self._matching_result(item, index, matching_context)
            coverage_failure = self._coverage_failure(
                item,
                result,
                context["results"],
                record_type,
                context["historical_ids"],
            )
            audited_item, lifecycle = self._audit_record(
                item,
                result,
                coverage_failure,
                context["lifecycle_by_id"].get(item.id),
                context["audit_context"],
            )
            audited.append(audited_item)
            if lifecycle is not None:
                lifecycles.append(lifecycle)
                if lifecycle.item_id:
                    seen_ids.add(lifecycle.item_id)
        return audited, lifecycles, seen_ids

    def _audit_record(
        self,
        item: ReviewFinding,
        result: dict[str, Any] | None,
        coverage_failure: str | None,
        lifecycle: ReviewFindingLifecycle | None,
        context: dict[str, Any],
    ) -> tuple[ReviewFinding, ReviewFindingLifecycle | None]:
        """Apply one fail-closed audit result and lifecycle transition."""
        prior_status = lifecycle.status if lifecycle is not None else item.status
        if self._is_terminal_record(item, prior_status):
            status = self._terminal_status(item, prior_status)
            explanation = (
                lifecycle.status_explanation
                if lifecycle is not None
                else self._item_explanation(item)
            )
        elif coverage_failure:
            status = ReviewFindingStatus.OPEN
            explanation = coverage_failure
        else:
            status, explanation = self._status_from_result(result)

        materialized = self._materialize_item(
            item, status, explanation, context["repo_path"],
        )
        projected = self._project_lifecycle({
            "item_id": item.id,
            "lifecycle": lifecycle,
            "status": status,
            "explanation": explanation,
            "audit_sha": context["audit_sha"],
        })
        return materialized, projected

    def _coverage_failure(
        self,
        item: ReviewFinding,
        result: dict[str, Any] | None,
        results: list[dict[str, Any]],
        record_type: str,
        historical_ids: set[str],
    ) -> str | None:
        """Return a deterministic failure when audit coverage is incomplete."""
        result_ids = {
            self._result_id(candidate)
            for candidate in results
            if self._result_id(candidate)
        }
        unknown_ids = sorted(result_ids - historical_ids)
        if unknown_ids:
            return (
                "Audit coverage incomplete: unknown result ID(s): "
                + ", ".join(unknown_ids)
            )
        if not result_ids and result is not None:
            return None
        if not item.id and not result_ids:
            return None
        matching = [
            candidate
            for candidate in results
            if self._result_id(candidate) == item.id
        ]
        if len(matching) > 1:
            return (
                f"Audit coverage incomplete: duplicate results for {record_type} "
                f"{item.id}."
            )
        if not matching:
            return f"Audit coverage incomplete: no result for {record_type} {item.id}."
        if not self._result_matches_type(matching[0], record_type):
            return (
                f"Audit coverage incomplete: result for {item.id} has the wrong "
                f"record type; expected {record_type}."
            )
        return None

    def _is_terminal_record(
        self, item: ReviewFinding, prior_status: ReviewFindingStatus,
    ) -> bool:
        terminal_statuses = {
            ReviewFindingStatus.RESOLVED,
            ReviewFindingStatus.DISMISSED,
        }
        return prior_status in terminal_statuses or item.status in terminal_statuses

    def _terminal_status(
        self, item: ReviewFinding, prior_status: ReviewFindingStatus,
    ) -> ReviewFindingStatus:
        if prior_status in {
            ReviewFindingStatus.RESOLVED,
            ReviewFindingStatus.DISMISSED,
        }:
            return prior_status
        return item.status

    def _status_from_result(
        self, result: dict[str, Any] | None,
    ) -> tuple[ReviewFindingStatus, str]:
        """Return a status while requiring proof for resolution."""
        fallback = "Remediation was not proven; the record remains open."
        if not isinstance(result, dict):
            return ReviewFindingStatus.OPEN, fallback
        reasoning = result.get("reasoning")
        if isinstance(reasoning, str):
            if self._is_proven_resolution(result, reasoning):
                return ReviewFindingStatus.RESOLVED, reasoning.strip()
            if reasoning.strip():
                return ReviewFindingStatus.OPEN, reasoning.strip()
        return ReviewFindingStatus.OPEN, fallback

    def _is_proven_resolution(
        self, result: dict[str, Any], reasoning: object,
    ) -> bool:
        return (
            str(result.get("status", "")).lower() == "resolved"
            and isinstance(reasoning, str)
            and self._has_resolution_evidence(reasoning)
        )

    def _has_resolution_evidence(self, reasoning: str) -> bool:
        """Require a cited path and a concrete remediation outcome."""
        has_path = re.search(
            r"\b[\w./-]+\.[A-Za-z0-9_]+(?::\d+)?\b", reasoning,
        )
        normalized = reasoning.lower()
        proof_markers = (
            "acceptance criteria",
            "reproduction",
            "no longer triggers",
            "tests pass",
            "tests passed",
            "verified",
        )
        return has_path is not None and any(
            marker in normalized for marker in proof_markers
        )

    def _project_lifecycle(
        self, context: dict[str, Any],
    ) -> ReviewFindingLifecycle | None:
        item_id = context["item_id"]
        lifecycle = context["lifecycle"]
        status = context["status"]
        explanation = context["explanation"]
        audit_sha = context["audit_sha"]
        if not item_id or not audit_sha:
            return lifecycle
        if lifecycle is None:
            lifecycle = ReviewFindingLifecycle.first_appearance(
                item_id, audit_sha,
            )
        assert lifecycle is not None
        if status is ReviewFindingStatus.DISMISSED:
            return lifecycle.dismiss(audit_sha, explanation=explanation)
        return lifecycle.audit(
            audit_sha,
            present=True,
            proof=status is ReviewFindingStatus.RESOLVED,
            explanation=explanation,
        )

    def _materialize_item(
        self,
        item: ReviewFinding,
        status: ReviewFindingStatus,
        explanation: str,
        repo_path: Path,
    ) -> ReviewFinding:
        """Render lifecycle status and only current code evidence."""
        values: dict[str, Any] = {
            "status": status,
        }
        if hasattr(item, "status_explanation"):
            values["status_explanation"] = explanation
        if not self._current_code_exists(repo_path, item):
            values["current_code"] = ""
            values["suggested_fix"] = ""
        return replace(item, **values)

    def _current_code_exists(self, repo_path: Path, item: ReviewFinding) -> bool:
        if not item.file_path or not item.current_code:
            return True
        current_file = self._read_evidence_file(repo_path, item.file_path)
        if current_file is None:
            return False
        return self._snippet_matcher.matches(
            item.current_code, repo_path / item.file_path
        )

    def _read_evidence_file(
        self, repo_path: Path, file_path: str,
    ) -> str | None:
        try:
            return (repo_path / file_path).read_text()
        except (OSError, UnicodeDecodeError):
            return None

    def _contains_evidence(self, current_file: str, evidence: str) -> bool:
        current_lines = self._non_empty_lines(current_file)
        evidence_lines = self._non_empty_lines(evidence)
        return bool(evidence_lines) and evidence_lines <= current_lines

    def _non_empty_lines(self, text: str) -> set[str]:
        return {
            line.strip() for line in text.splitlines() if line.strip()
        }

    def _item_explanation(self, item: ReviewFinding) -> str:
        """Read a materialized explanation when supported by ReviewFinding."""
        explanation = getattr(item, "status_explanation", "")
        return explanation if isinstance(explanation, str) else ""

    def _normalized_results(
        self, results: list[dict[str, Any]] | None,
    ) -> list[dict[str, Any]]:
        """Accept only a well-formed result list; malformed input fails closed."""
        if not isinstance(results, list):
            return []
        return [result for result in results if isinstance(result, dict)]

    def _matching_result(
        self,
        item: ReviewFinding,
        index: int,
        context: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Match by ID, retaining positional matching for legacy transcripts."""
        result = self._result_by_id(item, context)
        if result is not None:
            return result
        if context["has_result_ids"]:
            return None
        return self._result_by_index(index, context)

    def _result_by_id(
        self, item: ReviewFinding, context: dict[str, Any],
    ) -> dict[str, Any] | None:
        for result in context["results"]:
            result_id = self._result_id(result)
            if result_id != item.id or not result_id:
                continue
            if self._result_matches_type(result, context["record_type"]):
                return result
        return None

    def _result_matches_type(
        self, result: dict[str, Any], record_type: str,
    ) -> bool:
        result_type = self._result_type(result)
        return not result_type or result_type == record_type

    def _result_by_index(
        self, index: int, context: dict[str, Any],
    ) -> dict[str, Any] | None:
        expected_index = (
            index
            if context["record_type"] == "item"
            else context["item_count"] + index
        )
        for result in context["results"]:
            if result.get("finding_index") == expected_index:
                return result
        return None

    def _result_id(self, result: dict[str, Any]) -> str:
        """Return a finding identifier from the auditor result."""
        for key in ("finding_id", "item_id", "suggestion_id"):
            value = result.get(key)
            if isinstance(value, str) and value:
                return value
        return ""

    def _result_type(self, result: dict[str, Any]) -> str:
        """Normalize the optional item-versus-suggestion result section."""
        value = result.get("record_type", result.get("section", ""))
        if not isinstance(value, str):
            return "__invalid__"
        normalized = value.lower().strip()
        if not normalized:
            return ""
        if normalized in {"finding", "findings", "item", "items"}:
            return "item"
        if normalized in {"suggestion", "suggestions"}:
            return "suggestion"
        return "__invalid__"

    def _format_findings(
        self,
        items: list[ReviewFinding],
        context: dict[str, Any],
    ) -> str:
        """Render item and suggestion history with stable identifiers."""
        sections = [
            "## ITEMS\n\n" + self._format_section(
                items, "item", context,
            ),
            "## SUGGESTIONS\n\n" + self._format_section(
                context["suggestions"], "suggestion", context,
            ),
        ]
        return "\n\n".join(section for section in sections if section.strip())

    def _format_section(
        self,
        records: list[ReviewFinding],
        record_type: str,
        context: dict[str, Any],
    ) -> str:
        return "\n\n".join(
            self._format_finding({
                "index": index,
                "item": item,
                "repo_path": context["repo_path"],
                "record_type": record_type,
                "lifecycle": context["lifecycles"].get(item.id),
                "current_sha": context["current_sha"],
            })
            for index, item in enumerate(records)
        )

    def _format_finding(self, context: dict[str, Any]) -> str:
        """Render one historical record with enriched remediation context."""
        item = context["item"]
        lifecycle = context["lifecycle"]
        file_path = self._text_or(item.file_path, "")
        file_content = self._read_current_file(
            context["repo_path"], file_path,
        )
        finding_id = self._text_or(item.id, "(legacy positional)")
        display_path = self._text_or(item.file_path, "(unknown)")
        detection_method = self._text_or(
            item.detection_method, "(none)",
        )
        reproduction = self._text_or(item.reproduction, "(none)")
        acceptance = self._text_or(
            item.acceptance_criteria, "(none)",
        )
        return (
            f"## Finding {context['index']}\n\n"
            f"- **Record type:** {context['record_type']}\n"
            f"- **Finding ID:** `{finding_id}`\n"
            f"- **File:** `{display_path}`\n"
            f"- **Severity:** {item.severity.value}\n"
            f"- **Category:** {item.category.value}\n"
            f"- **Description:** {item.description}\n"
            f"- **Detection method:** {detection_method}\n"
            f"- **Reproduction:** {reproduction}\n"
            f"- **Acceptance criteria:** {acceptance}\n"
            f"- **First seen commit:** `{self._lifecycle_sha(lifecycle)}`\n"
            f"- **Current audit commit:** "
            f"`{self._text_or(context['current_sha'], '(unknown)')}`\n"
            f"- **Current code:**\n```\n{item.current_code}\n```\n"
            f"- **File content (current):**\n```\n{file_content}\n```\n"
        )

    def _text_or(self, value: str | None, fallback: str) -> str:
        return value or fallback

    def _lifecycle_sha(self, lifecycle: ReviewFindingLifecycle | None) -> str:
        if lifecycle is None:
            return "(unknown)"
        return lifecycle.first_seen_sha

    def _read_current_file(self, repo_path: Path, file_path: str) -> str:
        """Read the current file text, truncated, for auditing context."""
        if not file_path:
            return ""
        full_path = repo_path / file_path
        try:
            return full_path.read_text()[:2000]
        except (OSError, UnicodeDecodeError):
            return "(file could not be read)"

    def _publish_exchange(
        self,
        repo_path: Path,
        review_session: str,
        system_prompt: str,
        transcript: list[ConversationMessage],
    ) -> None:
        """Emit the finished audit exchange for the transcript log."""
        if self._command_bus is None:
            return
        self._command_bus.dispatch(AgentExchangeEvent(
            role=SubAgentRole.AUDITOR,
            phase_name="Remediation Audit",
            pr_identifier_service=PRIdentifierService.derive(repo_path),
            review_session=review_session,
            messages=transcript,
        ))
