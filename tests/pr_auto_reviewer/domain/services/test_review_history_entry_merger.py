from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.services.review_history_entry_merger import (
    ReviewHistoryEntryMerger,
)
from pr_auto_reviewer.domain.value_objects.issue_category import IssueCategory
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity
from pr_auto_reviewer.domain.value_objects.review_finding_status import (
    ReviewFindingStatus,
)


def _item(
    *,
    item_id: str = "",
    description: str = "Issue",
    status: ReviewFindingStatus = ReviewFindingStatus.OPEN,
) -> ReviewFinding:
    return ReviewFinding(
        severity=ItemSeverity.MINOR,
        category=IssueCategory.BUG,
        file_path="src/main.py",
        description=description,
        id=item_id,
        status=status,
    )


class TestReviewHistoryEntryMerger:
    def test_suppresses_active_duplicate_and_prepares_fresh_entry(self) -> None:
        merger = ReviewHistoryEntryMerger()
        fresh = _item(item_id="new", description="Different issue")

        result = merger.merge(
            entries=[_item(item_id="old"), fresh],
            audited=(_item(item_id="old"),),
            reserved=set(),
            include_keys=False,
        )

        assert result == [fresh]
        assert result[0].status is ReviewFindingStatus.CREATED
        assert result[0].status_explanation == "First appearance in review"

    def test_allocates_new_id_when_reserved(self) -> None:
        result = ReviewHistoryEntryMerger().merge(
            entries=[_item(item_id="reserved")],
            audited=(),
            reserved={"reserved"},
            include_keys=False,
        )

        assert len(result) == 1
        assert result[0].id != "reserved"
    def test_suppresses_dismissed_duplicate(self) -> None:
        dismissed = _item(
            item_id="dismissed",
            description="Not actionable",
            status=ReviewFindingStatus.DISMISSED,
        )

        result = ReviewHistoryEntryMerger().merge(
            entries=[_item(item_id="new", description="Not actionable")],
            audited=(dismissed,),
            reserved=set(),
            include_keys=False,
        )

        assert result == []

    def test_allows_resolved_recurrence_with_new_identity(self) -> None:
        resolved = _item(
            item_id="resolved",
            description="Fixed issue",
            status=ReviewFindingStatus.RESOLVED,
        )

        result = ReviewHistoryEntryMerger().merge(
            entries=[_item(item_id="new", description="Fixed issue")],
            audited=(resolved,),
            reserved=set(),
            include_keys=False,
        )

        assert len(result) == 1
        assert result[0].status is ReviewFindingStatus.CREATED
        assert result[0].id != "resolved"
