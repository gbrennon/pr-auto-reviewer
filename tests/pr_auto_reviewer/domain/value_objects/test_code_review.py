from dataclasses import FrozenInstanceError

import pytest

from pr_auto_reviewer.domain import (
    CodeReview,
    ItemSeverity,
    ReviewFinding,
    ReviewVerdict,
)


class TestCodeReview:
    """Tests for CodeReview value object."""

    def test_creation_with_items(self) -> None:
        items = [
            ReviewFinding(id="id-1",
                severity=ItemSeverity.CRITICAL,
                category="security",
                file_path="x.py",
                description="Fix SQL injection",
            ),
        ]
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            summary="Security issue found",
            items=items,
            model_used="llama3",
            reason="test reason",
        )
        assert review.verdict == ReviewVerdict.CHANGES_REQUESTED
        assert review.summary == "Security issue found"
        assert len(review.items) == 1
        assert review.model_used == "llama3"

    def test_items_are_required(self) -> None:
        with pytest.raises(TypeError, match="missing 1 required positional argument: 'items'"):
            CodeReview(
                verdict=ReviewVerdict.APPROVED,
                summary="LGTM",
                reason="test reason",
                model_used="test model",
            )

    def test_equality_same(self) -> None:
        a = CodeReview(verdict=ReviewVerdict.APPROVED, summary="OK", items=[], reason="test reason", model_used="test model")
        b = CodeReview(verdict=ReviewVerdict.APPROVED, summary="OK", items=[], reason="test reason", model_used="test model")
        assert a == b

    def test_equality_different_verdict(self) -> None:
        a = CodeReview(verdict=ReviewVerdict.APPROVED, summary="OK", items=[], reason="test reason", model_used="test model")
        b = CodeReview(verdict=ReviewVerdict.CHANGES_REQUESTED, summary="OK", items=[], reason="test reason", model_used="test model")
        assert a != b

    def test_equality_different_items(self) -> None:
        item = ReviewFinding(id="id-1",
            severity=ItemSeverity.MINOR,
            category="style",
            file_path="x.py",
            description="desc",
        )
        a = CodeReview(verdict=ReviewVerdict.APPROVED, summary="OK", items=[item], reason="test reason", model_used="test model")
        b = CodeReview(verdict=ReviewVerdict.APPROVED, summary="OK", items=[], reason="test reason", model_used="test model")
        assert a != b

    def test_immutability(self) -> None:
        review = CodeReview(verdict=ReviewVerdict.APPROVED, summary="OK", items=[], reason="test reason", model_used="test model")
        with pytest.raises(FrozenInstanceError):
            setattr(review, "summary", "changed")

    def test_hash_consistency(self) -> None:
        review = CodeReview(verdict=ReviewVerdict.APPROVED, summary="OK", items=[], reason="test reason", model_used="test model")
        with pytest.raises(TypeError, match="unhashable"):
            hash(review)