from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.services.review_history_entry_identity import (
    ReviewHistoryEntryIdentity,
)
from pr_auto_reviewer.domain.value_objects.issue_category import IssueCategory
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity


def _item(**kwargs: str) -> ReviewFinding:
    return ReviewFinding(
        severity=ItemSeverity.MINOR,
        category=IssueCategory.BUG,
        file_path="src/main.py",
        description="  same   issue ",
        **kwargs,
    )


class TestReviewHistoryEntryIdentity:
    def test_signature_normalizes_current_code(self) -> None:
        signature = ReviewHistoryEntryIdentity().signature(
            _item(current_code="  return   value  ")
        )

        assert signature == ("src/main.py", "return value")

    def test_signature_uses_normalized_description_without_code(self) -> None:
        signature = ReviewHistoryEntryIdentity().signature(_item())

        assert signature == ("src/main.py", "same issue")
