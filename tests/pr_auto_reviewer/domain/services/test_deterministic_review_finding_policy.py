from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.services.deterministic_review_finding_policy import (
    DeterministicReviewFindingPolicy,
)
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.issue_category import IssueCategory
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict


def _review() -> CodeReview:
    return CodeReview(
        verdict=ReviewVerdict.APPROVED,
        reason="No blocking issues.",
        summary="Reviewed.",
        items=[
            ReviewFinding(
                severity=ItemSeverity.INFO,
                category=IssueCategory.MAINTAINABILITY,
                file_path="src/main.py",
                description="Existing item",
                current_code="keep",
            ),
        ],
        model_used="test-model",
    )


class TestDeterministicReviewFindingPolicy:
    def test_finds_added_noisy_info_log(self) -> None:
        items = DeterministicReviewFindingPolicy().find_noisy_info_logs(
            "+++ b/src/main.py\n+logger.info(\"GET /users\")\n"
        )

        assert len(items) == 1
        assert items[0].file_path == "src/main.py"
        assert items[0].suggested_fix == 'logger.debug("GET /users")'

    def test_merge_preserves_verdict_and_prepends_detected_items(self) -> None:
        merged = DeterministicReviewFindingPolicy().merge(
            _review(),
            "+++ b/src/main.py\n+logger.info(\"response: %s\", value)\n",
        )

        assert merged.verdict is ReviewVerdict.APPROVED
        assert merged.items[0].current_code.startswith("logger.info")
        assert merged.items[1].current_code == "keep"
