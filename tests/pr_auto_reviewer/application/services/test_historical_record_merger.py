from pr_auto_reviewer.application.services.historical_record_merger import (
    HistoricalRecordMerger,
)
from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.issue_category import IssueCategory
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity
from pr_auto_reviewer.domain.value_objects.review_finding_status import (
    ReviewFindingStatus,
)
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict


class TestHistoricalRecordMerger:
    def test_marks_fresh_items_and_suggestions_created(self) -> None:
        finding = ReviewFinding(
            id="item-1",
            severity=ItemSeverity.MINOR,
            category=IssueCategory.BUG,
            file_path="src/main.py",
            description="New finding",
        )
        suggestion = ReviewFinding(
            id="suggestion-1",
            severity=ItemSeverity.INFO,
            category=IssueCategory.STYLE,
            file_path="src/main.py",
            description="New suggestion",
        )
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="Needs work",
            summary="Findings",
            items=[finding],
            suggestions=[suggestion],
            model_used="test-model",
        )

        merged = HistoricalRecordMerger().merge(review)

        assert merged.items[0].status is ReviewFindingStatus.CREATED
        assert merged.suggestions[0].status is ReviewFindingStatus.CREATED
        assert merged.items[0].status_explanation == "First appearance in review"
        assert (
            merged.suggestions[0].status_explanation
            == "First appearance in review"
        )
