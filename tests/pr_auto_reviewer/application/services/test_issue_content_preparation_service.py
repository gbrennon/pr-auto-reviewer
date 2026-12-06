"""Application-layer tests for IssueContentPreparationService."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from pr_auto_reviewer.application.services.issue_content_preparation_service import (
    IssueContentPreparationService,
)
from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.exceptions.review_budget_exhausted_error import (
    ReviewBudgetExhaustedError,
)
from pr_auto_reviewer.domain.value_objects.issue_category import IssueCategory
from pr_auto_reviewer.domain.value_objects.issue_content import IssueContent
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId
from tests.fakes import FakeConversationPromptRenderer
from tests.fakes.fake_logger import FakeLogger


class TestIssueContentPreparationService:
    def _fallback_content(
        self, pr_id: PullRequestId, finding: ReviewFinding, response: str = ""
    ) -> IssueContent:
        mock_chat_port = MagicMock()
        mock_chat_port.send.return_value = response
        return self._build_service(mock_chat_port).prepare(pr_id, finding)

    @pytest.fixture
    def _item(self) -> ReviewFinding:
        return ReviewFinding(
            id="item-1",
            severity=ItemSeverity.MAJOR,
            category=IssueCategory.BUG,
            file_path="src/main.py",
            description="Null check missing",
        )

    @pytest.fixture
    def _pr_id(self) -> PullRequestId:
        return PullRequestId(repository="owner/repo", number=42)

    def _build_service(self,
        mock_chat_port: MagicMock, logger: FakeLogger | None = None
    ) -> IssueContentPreparationService:
        return IssueContentPreparationService(
            chat_port=mock_chat_port,
            prompt_renderer=FakeConversationPromptRenderer(),
            logger=logger if logger is not None else FakeLogger(),
        )

    def test_empty_llm_response_uses_fallback(self) -> None:
        finding = ReviewFinding(
            id="id-1",
            severity=ItemSeverity.INFO,
            category="general",
            file_path=None,
            description="Fix typo",
        )

        content = self._fallback_content(
            PullRequestId(repository="owner/repo", number=42), finding
        )

        assert content.title == "[INFO] general: Fix typo"

    def test_fallback_includes_current_code_and_suggested_fix(self) -> None:
        finding = ReviewFinding(
            id="id-1",
            severity=ItemSeverity.MAJOR,
            category="bug",
            file_path="src/main.py",
            description="Off-by-one error",
            current_code="for i in range(len(items)):",
            suggested_fix="for item in items:",
        )

        content = self._fallback_content(
            PullRequestId(repository="owner/repo", number=1), finding
        )

        assert "### Current Code" in content.body
        assert "for i in range(len(items)):" in content.body
        assert "### Suggested Fix" in content.body
        assert "for item in items:" in content.body

    def test_fallback_title_and_body_include_finding_fields(self) -> None:
        pr_id = PullRequestId(repository="owner/repo", number=42)
        finding = ReviewFinding(
            id="id-3",
            severity=ItemSeverity.MAJOR,
            category=IssueCategory.BUG,
            file_path="src/utils.py",
            description="Off-by-one error in loop boundary",
        )

        content = self._fallback_content(pr_id, finding)

        assert content.title == "[MAJOR] bug: Off-by-one error in loop boundary"
        assert "owner/repo#42" in content.body
        assert "Review Item id-3" in content.body
        assert "- **Severity:** MAJOR" in content.body
        assert "- **Category:** bug" in content.body
        assert "`src/utils.py`" in content.body
        assert "Off-by-one error in loop boundary" in content.body

    def test_fallback_title_truncates_long_description(self) -> None:
        description = "A" * 200
        finding = ReviewFinding(
            id="id-1",
            severity=ItemSeverity.INFO,
            category="general",
            file_path=None,
            description=description,
        )

        content = self._fallback_content(
            PullRequestId(repository="owner/repo", number=42), finding
        )

        assert content.title == "[INFO] general: " + ("A" * 80) + "…"
        assert description in content.body

    def test_fallback_title_truncates_on_word_boundary(self) -> None:
        description = (
            "Fixes the validation logic in several places where the "
            "previous implementation skipped required checks entirely "
            "for legacy request payloads"
        )
        finding = ReviewFinding(
            id="id-1",
            severity=ItemSeverity.INFO,
            category="general",
            file_path=None,
            description=description,
        )

        content = self._fallback_content(
            PullRequestId(repository="owner/repo", number=42), finding
        )

        assert content.title.endswith("…")
        stem = content.title[len("[INFO] general: ") : -1]
        assert stem == description[: len(stem)]
        assert stem.split()[-1] in description.split()

    def test_fallback_title_uses_full_short_description(self) -> None:
        finding = ReviewFinding(
            id="id-1",
            severity=ItemSeverity.INFO,
            category="general",
            file_path="x.py",
            description="Fix typo",
        )

        content = self._fallback_content(
            PullRequestId(repository="owner/repo", number=42), finding
        )

        assert content.title.endswith("Fix typo")

    def test_fallback_title_uses_uppercase_severity(self) -> None:
        finding = ReviewFinding(
            id="id-1",
            severity=ItemSeverity.MINOR,
            category="docs",
            file_path="README.md",
            description="Fix typo",
        )

        content = self._fallback_content(
            PullRequestId(repository="owner/repo", number=42), finding
        )

        assert content.title == "[MINOR] docs: Fix typo"
        assert "MINOR" in content.body
        assert "minor" not in content.title

    def test_fallback_uses_no_specific_file_marker(self) -> None:
        finding = ReviewFinding(
            id="id-2",
            severity=ItemSeverity.INFO,
            category="style",
            file_path=None,
            description="Consider using f-strings",
        )

        content = self._fallback_content(
            PullRequestId(repository="owner/repo", number=42), finding
        )

        assert "_(no specific file)_" in content.body
        assert "`" not in content.body.split("**File:**")[1].split("\n")[0]

    def test_invalid_llm_json_uses_fallback(self) -> None:
        finding = ReviewFinding(
            id="id-1",
            severity=ItemSeverity.INFO,
            category="general",
            file_path=None,
            description="Fix typo",
        )

        content = self._fallback_content(
            PullRequestId(repository="owner/repo", number=42),
            finding,
            response="not json",
        )

        assert content.title == "[INFO] general: Fix typo"

    def test_logs_chat_failure_with_exception_details(
        self, _pr_id: PullRequestId, _item: ReviewFinding
    ) -> None:
        mock_chat_port = MagicMock()
        mock_chat_port.send.side_effect = RuntimeError("LLM connection timeout")
        logger = FakeLogger()
        service = self._build_service(mock_chat_port, logger)

        content = service.prepare(_pr_id, _item)

        assert logger.calls == [
            (
                "warning",
                (
                    "Sub-agent issue content preparation failed for item "
                    "item-1 on owner/repo#42: LLM connection timeout"
                ),
            )
        ]
        assert content.title == "[MAJOR] bug: Null check missing"

    def test_budget_exhaustion_uses_fallback(
        self, _pr_id: PullRequestId, _item: ReviewFinding
    ) -> None:
        mock_chat_port = MagicMock()
        mock_chat_port.send.side_effect = ReviewBudgetExhaustedError(
            "conversation budget exhausted"
        )

        content = self._build_service(mock_chat_port).prepare(_pr_id, _item)

        assert content.title == "[MAJOR] bug: Null check missing"
        assert "Review Item item-1 from owner/repo#42" in content.body
        assert "Review Item item-1 from owner/repo#42" in content.body

    def test_prepares_content_from_domain_values(
        self, _pr_id: PullRequestId, _item: ReviewFinding
    ) -> None:
        mock_chat_port = MagicMock()
        mock_chat_port.send.return_value = (
            '{"title": "Domain Title", "body": "Domain Body"}'
        )
        service = self._build_service(mock_chat_port)

        content = service.prepare(_pr_id, _item)

        assert content.title == "Domain Title"
        assert content.body == "Domain Body"
