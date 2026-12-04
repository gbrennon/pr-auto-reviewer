from dataclasses import FrozenInstanceError

import pytest

from pr_auto_reviewer.domain import ItemSeverity, ReviewFinding, ReviewFindingStatus


class TestReviewFinding:
    """Tests for ReviewFinding value object."""

    def test_creation_with_all_fields(self) -> None:
        item = ReviewFinding(
            severity=ItemSeverity.CRITICAL,
            category="security",
            file_path="src/main.py",
            description="SQL injection vulnerability",
            id="test-0001",
        )
        assert item.id == "test-0001"
        assert item.severity == ItemSeverity.CRITICAL
        assert item.category == "security"
        assert item.file_path == "src/main.py"
        assert item.description == "SQL injection vulnerability"

    def test_creation_without_file_path(self) -> None:
        item = ReviewFinding(
            severity=ItemSeverity.INFO,
            category="style",
            file_path=None,
            description="Consider adding type hints",
            id="test-0002",
        )
        assert item.file_path is None

    def test_equality_same_fields(self) -> None:
        a = ReviewFinding(
            severity=ItemSeverity.MAJOR,
            category="bug",
            file_path="x.py",
            description="desc",
            id="a1b2",
        )
        b = ReviewFinding(
            severity=ItemSeverity.MAJOR,
            category="bug",
            file_path="x.py",
            description="desc",
            id="a1b2",
        )
        assert a == b

    def test_equality_different_number(self) -> None:
        a = ReviewFinding(
            severity=ItemSeverity.MAJOR,
            category="bug",
            file_path="x.py",
            description="desc",
            id="a1b2",
        )
        b = ReviewFinding(
            severity=ItemSeverity.MAJOR,
            category="bug",
            file_path="x.py",
            description="desc",
            id="a1b3",
        )
        assert a != b

    def test_equality_different_severity(self) -> None:
        a = ReviewFinding(
            severity=ItemSeverity.MAJOR,
            category="bug",
            file_path="x.py",
            description="desc",
            id="a1b2",
        )
        b = ReviewFinding(
            severity=ItemSeverity.MINOR,
            category="bug",
            file_path="x.py",
            description="desc",
            id="b1b2",
        )
        assert a != b

    def test_immutability(self) -> None:
        item = ReviewFinding(
            severity=ItemSeverity.INFO,
            category="style",
            file_path=None,
            description="desc",
            id="test-immut",
        )
        with pytest.raises(FrozenInstanceError):
            setattr(item, "description", "changed")

    def test_hash_consistency(self) -> None:
        item = ReviewFinding(
            severity=ItemSeverity.CRITICAL,
            category="security",
            file_path="x.py",
            description="desc",
            id="test-hash",
        )
        assert hash(item) == hash(item)

    def test_dismissed_status_is_inactive(self) -> None:
        """Dismissed review items are represented by the lifecycle enum."""
        item = ReviewFinding(
            severity=ItemSeverity.INFO,
            category="style",
            file_path=None,
            description="dismissed suggestion",
            id="dismissed-item",
            status=ReviewFindingStatus.DISMISSED,
        )

        assert item.status is ReviewFindingStatus.DISMISSED
        assert item.is_open is False

    def test_invalid_status_is_rejected(self) -> None:
        """Unknown lifecycle values cannot enter the domain."""
        with pytest.raises(ValueError):
            ReviewFinding(
                severity=ItemSeverity.INFO,
                category="style",
                file_path=None,
                description="invalid",
                status="unknown",
            )
