from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any, cast

from pr_auto_reviewer.application.services.remediation_audit_service import (
    RemediationAuditService,
)
from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.messages.commands.audit_remediation_command import (
    AuditRemediationCommand,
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


class FakeAuditTranscriptRunner:
    """Fake transcript seam returning canned audit results."""

    def __init__(self, results: list[dict[str, Any]] | None) -> None:
        self._results = results

    def run(
        self,
        system_prompt: str,
        repo_path: Path,
        changed_files: list[str],
        base_sha: str,
    ) -> tuple[list[dict[str, Any]] | None, list[ConversationMessage]]:
        return self._results, []


class TestRemediationAuditExecute:
    """The auditor resolves historical records only with explicit proof."""

    def test_clears_stale_code_evidence_after_file_changes(
        self, tmp_path: Path,
    ) -> None:
        source = tmp_path / "src" / "a.py"
        source.parent.mkdir()
        source.write_text("new_code()\n")
        item = ReviewFinding(
            severity="major",
            category="correctness",
            file_path="src/a.py",
            description="old finding",
            current_code="old_code()",
            suggested_fix="new_code()",
            id="first",
        )
        command = self._command([item])
        command = replace(command, repo_path=tmp_path)
        service = self._build_service(
            FakeAuditTranscriptRunner([{
                "finding_id": "first",
                "status": "open",
                "reasoning": "src/a.py:1 still needs review",
            }]),
        )

        result = service.execute(command)

        assert result.items[0].current_code == ""
        assert result.items[0].suggested_fix == ""

    def test_missing_result_keeps_active_record_open_with_coverage_explanation(self) -> None:
        service = self._build_service(FakeAuditTranscriptRunner([]))

        result = service.execute(self._command(self._prior()))

        assert result.items[0].status is ReviewFindingStatus.OPEN
        assert "Audit coverage incomplete" in result.items[0].status_explanation

    def test_duplicate_results_keep_record_open_with_coverage_explanation(self) -> None:
        service = self._build_service(FakeAuditTranscriptRunner([
            {
                "finding_id": "first",
                "status": "resolved",
                "reasoning": "src/a.py:1 tests passed",
            },
            {
                "finding_id": "first",
                "status": "resolved",
                "reasoning": "src/a.py:1 tests passed",
            },
        ]))

        result = service.execute(self._command(self._prior()))

        assert result.items[0].status is ReviewFindingStatus.OPEN
        assert "duplicate" in result.items[0].status_explanation.lower()

    def test_unknown_result_id_does_not_satisfy_historical_coverage(self) -> None:
        service = self._build_service(FakeAuditTranscriptRunner([
            {
                "finding_id": "unknown",
                "status": "resolved",
                "reasoning": "src/a.py:1 tests passed",
            },
        ]))

        result = service.execute(self._command(self._prior()))

        assert all(item.status is ReviewFindingStatus.OPEN for item in result.items)
        assert all(
            "Audit coverage incomplete" in item.status_explanation
            for item in result.items
        )

    def test_successful_audit_returns_current_audit_sha(self) -> None:
        service = self._build_service(FakeAuditTranscriptRunner([
            {
                "finding_id": "first",
                "status": "open",
                "reasoning": "still present",
            },
            {
                "finding_id": "second",
                "status": "open",
                "reasoning": "still present",
            },
        ]))

        result = service.execute(self._command(self._prior(), current_sha="sha-123"))

        assert result.audit_sha == "sha-123"

    def test_matches_results_by_finding_id(self) -> None:
        service = self._build_service(
            FakeAuditTranscriptRunner([
                {
                    "finding_id": "second",
                    "status": "open",
                    "reasoning": "still present",
                },
                {
                    "finding_id": "first",
                    "status": "resolved",
                    "reasoning": "src/parser.py:10 current source and reproduction prove the fix",
                },
            ]),
        )

        result = service.execute(self._command(self._prior()))

        assert isinstance(result, ReviewAuditResult)
        assert [item.status for item in result.items] == [
            ReviewFindingStatus.RESOLVED,
            ReviewFindingStatus.OPEN,
        ]

    def test_resolves_only_with_non_empty_proof(self) -> None:
        service = self._build_service(
            FakeAuditTranscriptRunner([{
                "finding_id": "first",
                "status": "resolved",
                "reasoning": "  ",
            }])
        )

        result = service.execute(self._command(self._prior()))

        assert result.items[0].status is ReviewFindingStatus.OPEN

    def test_rejects_vague_resolution_reasoning(self) -> None:
        service = self._build_service(
            FakeAuditTranscriptRunner([{
                "finding_id": "first",
                "status": "resolved",
                "reasoning": "fixed",
            }])
        )

        result = service.execute(self._command(self._prior()))

        assert result.items[0].status is ReviewFindingStatus.OPEN

    def test_returns_lifecycle_transition_explanation(self) -> None:
        lifecycle = ReviewFindingLifecycle.first_appearance(
            "first", "old-sha", "first observed",
        )
        command = self._command(
            self._prior(), prior_lifecycles=(lifecycle,), current_sha="new-sha",
        )
        service = self._build_service(
            FakeAuditTranscriptRunner([{
                "finding_id": "first",
                "status": "resolved",
                "reasoning": "src/a.py:10 current source and reproduction prove the fix",
            }])
        )

        result = service.execute(command)

        assert result.lifecycles[0].status is ReviewFindingStatus.RESOLVED
        assert result.lifecycles[0].last_audited_sha == "new-sha"
        assert result.lifecycles[0].transitions[-1].explanation.startswith(
            "src/a.py:10"
        )

    def test_preserves_suggestion_section(self) -> None:
        suggestion = self._item("suggestion", status=ReviewFindingStatus.OPEN)
        service = self._build_service(
            FakeAuditTranscriptRunner([{
                "finding_id": "suggestion",
                "record_type": "suggestion",
                "status": "open",
                "reasoning": "still useful",
            }])
        )

        result = service.execute(
            self._command(self._prior(), prior_suggestions=[suggestion])
        )

        assert [item.id for item in result.items] == ["first", "second"]
        assert [item.id for item in result.suggestions] == ["suggestion"]
        assert result.suggestions[0].status is ReviewFindingStatus.OPEN

    def test_preserves_terminal_records(self) -> None:
        resolved = self._item("resolved", status=ReviewFindingStatus.RESOLVED)
        dismissed = self._item("dismissed", status=ReviewFindingStatus.DISMISSED)
        service = self._build_service(
            FakeAuditTranscriptRunner([
                {"finding_id": "resolved", "status": "open"},
                {"finding_id": "dismissed", "status": "resolved", "reasoning": "x"},
            ])
        )

        result = service.execute(
            self._command([resolved, dismissed], current_sha="new-sha")
        )

        assert [item.status for item in result.items] == [
            ReviewFindingStatus.RESOLVED,
            ReviewFindingStatus.DISMISSED,
        ]

    def test_defaults_active_records_open_when_transcript_aborts(self) -> None:
        service = self._build_service(FakeAuditTranscriptRunner(None))

        result = service.execute(self._command(self._prior()))

        assert all(item.status is ReviewFindingStatus.OPEN for item in result.items)

    def test_defaults_active_records_open_when_results_malformed(self) -> None:
        service = self._build_service(
            FakeAuditTranscriptRunner(cast(list[dict[str, Any]], ["bad"]))
        )

        result = service.execute(self._command(self._prior()))

        assert all(item.status is ReviewFindingStatus.OPEN for item in result.items)

    def test_ignores_result_with_unknown_record_type(self) -> None:
        service = self._build_service(
            FakeAuditTranscriptRunner([{
                "finding_id": "first",
                "record_type": "other",
                "status": "resolved",
                "reasoning": "untrusted proof",
            }])
        )

        result = service.execute(self._command(self._prior()))

        assert result.items[0].status is ReviewFindingStatus.OPEN

    def test_uses_positional_results_for_legacy_transcript(self) -> None:
        service = self._build_service(
            FakeAuditTranscriptRunner([{
                "finding_index": 1,
                "status": "resolved",
                "reasoning": "src/a.py:20 current source and reproduction prove the fix",
            }])
        )

        result = service.execute(self._command(self._prior()))

        assert [item.status for item in result.items] == [
            ReviewFindingStatus.OPEN,
            ReviewFindingStatus.RESOLVED,
        ]

    @classmethod
    def _item(cls, item_id: str, status: ReviewFindingStatus = ReviewFindingStatus.OPEN) -> ReviewFinding:
        return ReviewFinding(
            severity="major",
            category="correctness",
            file_path="src/a.py",
            description=item_id,
            id=item_id,
            status=status,
        )

    @classmethod
    def _prior(cls) -> list[ReviewFinding]:
        return [cls._item("first"), cls._item("second")]

    @classmethod
    def _command(
        cls,
        prior_items: list[ReviewFinding],
        prior_suggestions: list[ReviewFinding] | None = None,
        prior_lifecycles: tuple[ReviewFindingLifecycle, ...] = (),
        current_sha: str = "current-sha",
    ) -> AuditRemediationCommand:
        return AuditRemediationCommand(
            prior_items=prior_items,
            prior_suggestions=prior_suggestions or [],
            prior_lifecycles=prior_lifecycles,
            repo_path=Path("."),
            changed_files=["src/a.py"],
            review_session="s",
            current_sha=current_sha,
        )

    def _build_service(self,
        runner: FakeAuditTranscriptRunner,
    ) -> RemediationAuditService:
        return RemediationAuditService(
            transcript_runner=runner,
            audit_prompt="PROMPT\n{findings}",
            command_bus=None,
        )
