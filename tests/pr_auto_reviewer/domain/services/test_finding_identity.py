from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.services.finding_identity import FindingIdentity
from pr_auto_reviewer.domain.value_objects.issue_category import IssueCategory
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity


def _item(*, description: str, line: str, current_code: str = "") -> ReviewFinding:
    return ReviewFinding(
        severity=ItemSeverity.MINOR,
        category=IssueCategory.BUG,
        file_path="src/main.py",
        description=description,
        line=line,
        current_code=current_code,
    )


class TestFindingIdentity:
    def test_same_file_and_overlapping_lines_are_duplicates(self) -> None:
        identity = FindingIdentity()

        assert identity.is_duplicate(
            _item(description="same issue", line="10-12"),
            _item(description="other wording", line="12-14"),
        )

    def test_different_files_are_not_duplicates(self) -> None:
        identity = FindingIdentity()
        first = _item(description="same issue", line="10")
        second = ReviewFinding(
            severity=ItemSeverity.MINOR,
            category=IssueCategory.BUG,
            file_path="src/other.py",
            description="same issue",
            line="10",
        )

        assert not identity.is_duplicate(first, second)
