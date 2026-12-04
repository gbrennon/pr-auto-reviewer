"""Fixtures for ReviewBodyFormatter — captured from real CodeReview objects."""

from __future__ import annotations

from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview
from pr_auto_reviewer.domain.value_objects.issue_category import IssueCategory
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict


class BodyFormatterFixtures:
    """CodeReview objects captured from real review outputs."""

    @classmethod
    def review_with_items(cls, ) -> CodeReview:
        """A review with items, praise, and suggestions — typical real output."""
        return CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            model_used="code-review:latest",
            summary="Found several issues that need attention.",
            items=[
                ReviewFinding(id="id-0",
                    severity=ItemSeverity.MAJOR,
                    category=IssueCategory.BUG,
                    file_path="src/app.py",
                    line="42",
                    description="Null pointer dereference possible",
                    current_code="result = obj.method()",
                    suggested_fix="if obj is not None:\n    result = obj.method()",
                ),
                ReviewFinding(id="id-1",
                    severity=ItemSeverity.MINOR,
                    category=IssueCategory.STYLE,
                    file_path="src/utils.py",
                    line="15",
                    description="Use f-string instead of format()",
                    current_code='msg = "Hello {}".format(name)',
                    suggested_fix='msg = f"Hello {name}"',
                ),
            ],
            praise=[ReviewFinding(
                    severity="info",
                    category="general",
                    file_path="",
                    description="Clean separation of concerns",
                    line="",
                    id="",
                    current_code="",
                    suggested_fix="Clean separation of concerns",
                )],
            suggestions=[ReviewFinding(
                    severity="info",
                    category="general",
                    file_path="",
                    description="Consider adding integration tests",
                    line="",
                    id="",
                    current_code="",
                    suggested_fix="Consider adding integration tests",
                )],
            reason="test reason",
        )

    @classmethod
    def review_empty(cls, ) -> CodeReview:
        """A review with no items, praise, or suggestions — approved PR."""
        return CodeReview(
            items=[],
            verdict=ReviewVerdict.APPROVED,
            model_used="code-review:latest",
            summary="Looks good!",
            reason="test reason",
        )