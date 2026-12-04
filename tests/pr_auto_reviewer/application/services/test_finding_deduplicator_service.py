from pr_auto_reviewer.application.services.finding_deduplicator_service import (
    FindingDeduplicatorService,
)
from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.services.finding_identity import FindingIdentity
from pr_auto_reviewer.domain.services.finding_merge_policy import FindingMergePolicy
from pr_auto_reviewer.domain.value_objects.issue_category import IssueCategory
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity


def _finding(
    description: str,
    severity: ItemSeverity = ItemSeverity.MINOR,
    line: str = "",
    current_code: str = "",
) -> ReviewFinding:
    return ReviewFinding(
        id="finding",
        severity=severity,
        category=IssueCategory.BUG,
        file_path="src/main.py",
        description=description,
        line=line,
        current_code=current_code,
    )


class TestFindingDeduplicatorService:
    """Behavior of FindingDeduplicatorService.deduplicate."""

    def test_deduplicate_merges_identical_findings(self) -> None:
        findings = [_finding("Repeated issue"), _finding("Repeated issue")]

        merged = FindingDeduplicatorService().deduplicate(findings)

        assert len(merged) == 1

    def test_deduplicate_keeps_the_highest_severity(self) -> None:
        findings = [
            _finding("Repeated issue", ItemSeverity.MINOR),
            _finding("Repeated issue", ItemSeverity.MAJOR),
        ]

        merged = FindingDeduplicatorService().deduplicate(findings)

        assert merged[0].severity == ItemSeverity.MAJOR

    def test_deduplicate_merges_overlapping_code(self) -> None:
        findings = [
            _finding("First issue", current_code="value = 1"),
            _finding("Second issue", current_code="value = 1\nreturn value"),
        ]

        merged = FindingDeduplicatorService().deduplicate(findings)

        assert len(merged) == 1

    def test_deduplicate_merges_overlapping_lines_in_same_category(self) -> None:
        findings = [
            _finding("First issue", line="10-12"),
            _finding("Second issue", line="12-14"),
        ]

        merged = FindingDeduplicatorService().deduplicate(findings)

        assert len(merged) == 1


class TestFindingIdentity:
    """Behavior of the domain duplicate identity policy."""

    def test_normalizes_descriptions_and_requires_same_file(self) -> None:
        first = _finding("Repeated issue")
        second = ReviewFinding(
            id="second",
            severity=ItemSeverity.MINOR,
            category=IssueCategory.BUG,
            file_path="tests/main.py",
            description=(
                " Repeated issue. This was previously identified but may have "
                "additional instances. "
            ),
        )

        assert not FindingIdentity().is_duplicate(first, second)

    def test_rejects_line_overlap_without_code_or_category_match(self) -> None:
        first = _finding("First issue", line="10")
        second = ReviewFinding(
            id="second",
            severity=ItemSeverity.MINOR,
            category=IssueCategory.DESIGN,
            file_path="src/main.py",
            description="Second issue",
            line="10",
        )

        assert not FindingIdentity().is_duplicate(first, second)


class TestFindingMergePolicy:
    """Behavior of the domain duplicate merge policy."""

    def test_existing_item_wins_ties_and_supplies_fallback_evidence(self) -> None:
        existing = ReviewFinding(
            id="existing",
            severity=ItemSeverity.MINOR,
            category=IssueCategory.BUG,
            file_path="src/main.py",
            description="Repeated issue",
        )
        new = ReviewFinding(
            id="new",
            severity=ItemSeverity.MINOR,
            category=IssueCategory.BUG,
            file_path="src/main.py",
            description="Repeated issue",
            line="10",
            current_code="value = 1",
            suggested_fix="Use a constant",
        )

        merged = FindingMergePolicy().merge(existing, new)

        assert merged.id == "existing"
        assert merged.line == "10"
        assert merged.current_code == "value = 1"
        assert merged.suggested_fix == "Use a constant"
