from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.services.finding_merge_policy import FindingMergePolicy
from pr_auto_reviewer.domain.value_objects.issue_category import IssueCategory
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity


def _item(severity: ItemSeverity, **kwargs: str) -> ReviewFinding:
    return ReviewFinding(
        severity=severity,
        category=IssueCategory.BUG,
        file_path="src/main.py",
        description="Issue",
        **kwargs,
    )


class TestFindingMergePolicy:
    def test_prefers_higher_severity_and_keeps_secondary_evidence(self) -> None:
        merged = FindingMergePolicy().merge(
            _item(ItemSeverity.MINOR, id="old", current_code="old code"),
            _item(
                ItemSeverity.MAJOR,
                id="new",
                line="42",
                suggested_fix="fixed code",
            ),
        )

        assert merged.severity is ItemSeverity.MAJOR
        assert merged.id == "new"
        assert merged.line == "42"
        assert merged.current_code == "old code"
        assert merged.suggested_fix == "fixed code"

    def test_existing_item_wins_equal_severity(self) -> None:
        merged = FindingMergePolicy().merge(
            _item(ItemSeverity.MINOR, id="old"),
            _item(ItemSeverity.MINOR, id="new"),
        )

        assert merged.id == "old"
