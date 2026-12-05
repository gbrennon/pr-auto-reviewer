"""Tests that ReviewBodyRenderer.render surfaces every field, including nested.

Guards against empty or default-valued fields appearing in the rendered
review body: items, suggestions, and praise must render their real values
and items must be identified by ``id``, never ``number``.
"""

from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.issue_category import IssueCategory
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity
from pr_auto_reviewer.domain.value_objects.review_finding_status import (
    ReviewFindingStatus,
)
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict
from tests.fakes.fake_review_body_renderer_factory import FakeReviewBodyRendererFactory

_RENDERER = FakeReviewBodyRendererFactory.make()


def _full_review() -> CodeReview:
    return CodeReview(
        verdict=ReviewVerdict.CHANGES_REQUESTED,
        reason="Custom reason",
        summary="Custom summary",
        items=[
            ReviewFinding(
                id="i1",
                category=IssueCategory.BUG,
                severity=ItemSeverity.CRITICAL,
                file_path="a/b.py",
                description="item description",
                line="42",
                current_code="broken code",
                suggested_fix="fixed code",
            ),
        ],
        suggestions=[
                ReviewFinding(
                    severity="info",
                    category="general",
                    file_path="c.py",
                    description="suggestion description",
                    line="9",
                    current_code="tmp code",
                    suggested_fix="clean code",
                    id="s1",
                ),
            ],
            praise=[ReviewFinding(
                    severity="info",
                    category="general",
                    file_path="d.py",
                    description="praised design",
                    line="",
                    id="",
                    current_code="",
                    suggested_fix="praised design",
                )],
        model_used="model-x",
    )


def _multi_item_review() -> CodeReview:
    return CodeReview(
        verdict=ReviewVerdict.CHANGES_REQUESTED,
        reason="Custom reason",
        summary="Custom summary",
        items=[
            ReviewFinding(
                id="i1",
                category=IssueCategory.BUG,
                severity=ItemSeverity.MAJOR,
                file_path="a/b.py",
                description="first item",
                line="3",
                current_code="a",
                suggested_fix="b",
            ),
            ReviewFinding(
                id="i2",
                category=IssueCategory.STYLE,
                severity=ItemSeverity.MINOR,
                file_path="c/d.py",
                description="second item",
                line="7",
                current_code="c",
                suggested_fix="d",
            ),
        ],
        suggestions=[],
        praise=[],
        model_used="model-x",
    )


class TestReviewBodyRendererFields:
    """Every render field is populated with its real, non-default value."""

    def test_renders_verdict_reason_and_summary(self) -> None:
        body = _RENDERER.render(_full_review())
        assert "Changes Requested" in body
        assert "Custom reason" in body
        assert "Custom summary" in body

    def test_renders_model_used(self) -> None:
        assert "model-x" in _RENDERER.render(_full_review())

    def test_renders_all_nested_item_fields(self) -> None:
        body = _RENDERER.render(_full_review())
        assert "i1" in body
        assert "BUG" in body or "bug" in body
        assert "CRITICAL" in body
        assert "a/b.py" in body
        assert "42" in body
        assert "item description" in body
        assert "broken code" in body
        assert "fixed code" in body

    def test_renders_all_nested_suggestion_fields(self) -> None:
        body = _RENDERER.render(_full_review())
        assert "s1" in body
        assert "suggestion description" in body
        assert "c.py" in body
        assert "9" in body
        assert "tmp code" in body
        assert "clean code" in body

    def test_renders_numeric_suggestion_id_as_literal_text(self) -> None:
        review = CodeReview(
            items=[],
            verdict=ReviewVerdict.APPROVED,
            reason="Review reason",
            summary="Review summary",
            suggestions=[
                ReviewFinding(
                    id="329301",
                    severity=ItemSeverity.INFO,
                    category=IssueCategory.GENERAL,
                    file_path="src/example.rs",
                    description="Suggestion description",
                ),
            ],
            model_used="model-x",
        )

        body = _RENDERER.render(review)

        assert "`329301`. [OPEN] src/example.rs" in body

    def test_renders_all_nested_praise_fields(self) -> None:
        body = _RENDERER.render(_full_review())
        assert "praised design" in body
        assert "d.py" in body

    def test_items_are_identified_by_id_not_number(self) -> None:
        body = _RENDERER.render(_full_review())
        assert "\n`i1`. [OPEN] [bug] [CRITICAL] a/b.py:42" in body
        assert "number" not in body

    def test_each_item_is_rendered_under_its_own_non_empty_id(self) -> None:
        body = _RENDERER.render(_multi_item_review())
        assert "\n`i1`. [" in body
        assert "\n`i2`. [" in body
        assert "\n. [" not in body

    def test_no_default_values_in_rendered_body(self) -> None:
        body = _RENDERER.render(_full_review())
        for default in ("No issues found.", "[]"):
            assert default not in body

    def test_renders_repository_relative_paths_for_all_finding_types(
        self,
    ) -> None:
        relative_path = "src/main.py"
        review = CodeReview(
            verdict=ReviewVerdict.APPROVED,
            reason="Review reason",
            summary="Review summary",
            items=[
                ReviewFinding(
                    id="i1",
                    severity=ItemSeverity.MINOR,
                    category=IssueCategory.BUG,
                    file_path=relative_path,
                    description="Issue description",
                    line="1",
                ),
            ],
            suggestions=[
                ReviewFinding(
                    id="s1",
                    severity=ItemSeverity.INFO,
                    category=IssueCategory.GENERAL,
                    file_path=relative_path,
                    description="Suggestion description",
                ),
            ],
            praise=[
                ReviewFinding(
                    id="p1",
                    severity=ItemSeverity.INFO,
                    category=IssueCategory.GENERAL,
                    file_path=relative_path,
                    description="Praise description",
                ),
            ],
            model_used="model-x",
        )

        body = _RENDERER.render(review)

        assert body.count(relative_path) == 3
        assert "/cache/clones/repo/" not in body
        assert "/src/main.py" not in body

    def test_marks_each_review_finding_with_its_status(self) -> None:
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="Review reason",
            summary="Review summary",
            items=[
                ReviewFinding(
                    id="created-1",
                    severity=ItemSeverity.MAJOR,
                    category=IssueCategory.BUG,
                    file_path="src/created.py",
                    description="Created finding",
                    status=ReviewFindingStatus.CREATED,
                    status_explanation="First seen in this revision.",
                ),
                ReviewFinding(
                    id="open-1",
                    severity=ItemSeverity.MAJOR,
                    category=IssueCategory.BUG,
                    file_path="src/open.py",
                    description="Open finding",
                ),
                ReviewFinding(
                    id="resolved-1",
                    severity=ItemSeverity.MAJOR,
                    category=IssueCategory.BUG,
                    file_path="src/resolved.py",
                    description="Resolved finding",
                    status=ReviewFindingStatus.RESOLVED,
                ),
                ReviewFinding(
                    id="dismissed-1",
                    severity=ItemSeverity.MAJOR,
                    category=IssueCategory.BUG,
                    file_path="src/dismissed.py",
                    description="Dismissed finding",
                    status=ReviewFindingStatus.DISMISSED,
                ),
            ],
            suggestions=[
                ReviewFinding(
                    id="created-suggestion",
                    severity=ItemSeverity.INFO,
                    category=IssueCategory.GENERAL,
                    file_path="src/suggestion.py",
                    description="Created suggestion",
                    status=ReviewFindingStatus.CREATED,
                    status_explanation="Suggestion first appeared in this revision.",
                ),
            ],
            model_used="model-x",
        )

        body = _RENDERER.render(review)

        assert "`created-1`. [CREATED]" in body
        assert "`open-1`. [OPEN]" in body
        assert "`resolved-1`. [RESOLVED]" in body
        assert "`dismissed-1`. [DISMISSED]" in body
        assert "`created-suggestion`. [CREATED]" in body

    def test_renders_latest_transition_explanations(self) -> None:
        review = CodeReview(
            verdict=ReviewVerdict.APPROVED,
            reason="Review reason",
            summary="Review summary",
            items=[
                ReviewFinding(
                    id="transition-1",
                    severity=ItemSeverity.MINOR,
                    category=IssueCategory.BUG,
                    file_path="src/example.py",
                    description="Audited finding",
                    status=ReviewFindingStatus.OPEN,
                    status_explanation="Audit found the defect still present.",
                ),
            ],
            suggestions=[
                ReviewFinding(
                    id="transition-suggestion",
                    severity=ItemSeverity.INFO,
                    category=IssueCategory.GENERAL,
                    file_path="src/design.py",
                    description="Audited suggestion",
                    status=ReviewFindingStatus.RESOLVED,
                    status_explanation="The suggested design change is now present.",
                ),
            ],
            model_used="model-x",
        )

        body = _RENDERER.render(review)

        assert "**Status explanation:** Audit found the defect still present." in body
        assert (
            "**Status explanation:** The suggested design change is now present."
            in body
        )