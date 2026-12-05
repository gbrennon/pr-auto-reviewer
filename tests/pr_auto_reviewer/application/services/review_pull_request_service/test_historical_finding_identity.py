from dataclasses import replace

from pr_auto_reviewer.domain.services.review_history_policy import ReviewHistoryPolicy
from pr_auto_reviewer.domain.value_objects.review_audit_result import ReviewAuditResult
from pr_auto_reviewer.domain.value_objects.review_finding_status import (
    ReviewFindingStatus,
)

from ._helpers import *


class TestHistoricalFindingIdentity:
    """Historical review records are deduplicated only by stable identity."""

    @staticmethod
    def _item(
        item_id: str,
        code: str,
        description: str = "Finding",
    ) -> ReviewFinding:
        return ReviewFinding(
            id=item_id,
            severity=ItemSeverity.MINOR,
            category=IssueCategory.MAINTAINABILITY,
            file_path="src/mod.py",
            description=description,
            current_code=code,
        )

    @staticmethod
    def _review_with_items(*items: ReviewFinding) -> CodeReview:
        return CodeReview(
            verdict=ReviewVerdict.APPROVED,
            items=list(items),
            summary="Review",
            model_used="test",
            reason="test reason",
        )

    def test_repeated_identity_is_projected_once(self) -> None:
        first = self._item("item-1", "y = unsafe(x)")
        repeated = self._item("item-1", "y = safe(x)")
        pr = _pr(_pr_id(), _sha("old111")).add_review(
            self._review_with_items(first), _sha("old111")
        ).add_review(
            self._review_with_items(repeated), _sha("new222")
        )

        history = pr.historical_findings()

        assert [item.id for item in history] == ["item-1"]

    def test_distinct_identity_on_same_file_survives(self) -> None:
        first = self._item("item-1", "y = unsafe(x)")
        second = self._item("item-2", "y = other_problem()")
        pr = _pr(_pr_id(), _sha()).add_review(
            self._review_with_items(first, second), _sha()
        )

        history = pr.historical_findings()

        assert [item.id for item in history] == ["item-1", "item-2"]

    def test_whitespace_variation_with_distinct_identity_survives(self) -> None:
        first = self._item("item-1", "y   =  unsafe(x)\n")
        second = self._item("item-2", "y = unsafe(x)")
        pr = _pr(_pr_id(), _sha()).add_review(
            self._review_with_items(first, second), _sha()
        )

        history = pr.historical_findings()

        assert [item.id for item in history] == ["item-1", "item-2"]

    def test_distinct_empty_code_records_survive(self) -> None:
        first = self._item("item-1", "", "Missing class docstring")
        second = self._item("item-2", "", "Unused import os")
        pr = _pr(_pr_id(), _sha()).add_review(
            self._review_with_items(first, second), _sha()
        )

        history = pr.historical_findings()

        assert [item.description for item in history] == [
            "Missing class docstring",
            "Unused import os",
        ]

    def test_repeated_empty_code_identity_is_projected_once(self) -> None:
        first = self._item("item-1", "", "Missing class docstring")
        repeated = self._item("item-1", "", "Missing class docstring")
        pr = _pr(_pr_id(), _sha()).add_review(
            self._review_with_items(first), _sha()
        ).add_review(
            self._review_with_items(repeated), _sha("new222")
        )

        history = pr.historical_findings()

        assert [item.id for item in history] == ["item-1"]

    def test_new_pull_request_has_no_historical_records(self) -> None:
        pr = _pr(_pr_id(), _sha())

        history = pr.historical_findings()

        assert history == ()

    def test_terminal_recurrence_receives_a_new_identity(self) -> None:
        policy = ReviewHistoryPolicy()
        terminal = self._item("item-1", "y = unsafe(x)")
        terminal = replace(terminal, status=ReviewFindingStatus.RESOLVED)
        recurrence = self._item("item-1", "y = unsafe(x)")
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            items=[recurrence],
            summary="Review",
            model_used="test",
            reason="test reason",
        )

        merged = policy.merge(
            review,
            ReviewAuditResult(items=(terminal,)),
            frozenset(),
            review_contains_audit=True,
        )

        assert [item.id for item in merged.items] == ["item-1", merged.items[1].id]
        assert merged.items[1].id != "item-1"
    def test_active_history_suppresses_recurrence_and_rekeys_praise(self) -> None:
        policy = ReviewHistoryPolicy()
        active = replace(
            self._item("item-1", "y = unsafe(x)"),
            severity=ItemSeverity.MAJOR,
        )
        recurrence = self._item("item-1", "y = safe(x)")
        praise = self._item("item-1", "", "Clear naming")
        review = CodeReview(
            verdict=ReviewVerdict.APPROVED,
            items=[recurrence],
            praise=[praise],
            summary="Review",
            model_used="test",
            reason="test reason",
        )

        merged = policy.merge(
            review,
            ReviewAuditResult(items=(active,)),
            frozenset({"reserved"}),
            review_contains_audit=True,
        )

        assert [item.id for item in merged.items] == ["item-1"]
        assert merged.praise[0].id not in {"item-1", "reserved"}
        assert merged.verdict is ReviewVerdict.CHANGES_REQUESTED

    def test_blank_id_history_fails_closed_without_dropping_records(self) -> None:
        first = self._item("", "", "Missing first docstring")
        second = self._item("", "", "Missing second docstring")
        suggestion = self._item("", "", "Consider a second docstring")
        review = replace(
            self._review_with_items(first, second),
            suggestions=[suggestion],
        )
        pr = _pr(_pr_id(), _sha("old111")).add_review(
            review, _sha("old111")
        )
        diff = replace(
            _diff_fixture(pr.id, _sha("new222")),
            clone_path=Path("/tmp/review-repository"),
        )

        audited = ReviewHistoryPolicy().fail_closed(pr, diff)

        assert audited is not None
        assert [item.description for item in audited.items] == [
            "Missing first docstring",
            "Missing second docstring",
        ]
        assert [item.description for item in audited.suggestions] == [
            "Consider a second docstring",
        ]
        assert all(item.status is ReviewFindingStatus.OPEN for item in audited.items)
        assert all(
            item.status is ReviewFindingStatus.OPEN
            for item in audited.suggestions
        )
