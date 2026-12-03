"""Application-layer tests for IssueContentPreparationService."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from pr_auto_reviewer.application.serializers.issue_body_builder import (
    IssueBodyBuilder,
)
from pr_auto_reviewer.application.services.issue_content_preparation_service import (
    IssueContentPreparationService,
)
from pr_auto_reviewer.domain.entities.review_item import ReviewItem
from pr_auto_reviewer.domain.value_objects.issue_category import IssueCategory
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId
from tests.fakes import FakeConversationPromptRenderer
from tests.fakes.fake_logger import FakeLogger


class TestIssueContentPreparationService:
    @pytest.fixture
    def _pr_id(self) -> PullRequestId:
        return PullRequestId(repository="owner/repo", number=42)

    @pytest.fixture
    def _item(self) -> ReviewItem:
        return ReviewItem(
            id="item-1",
            severity=ItemSeverity.MAJOR,
            category=IssueCategory.BUG,
            file_path="src/main.py",
            description="Null check missing",
        )

    @staticmethod
    def _build_service(
        mock_chat_port: MagicMock, logger: FakeLogger | None = None
    ) -> IssueContentPreparationService:
        return IssueContentPreparationService(
            chat_port=mock_chat_port,
            issue_body_builder=IssueBodyBuilder(),
            prompt_renderer=FakeConversationPromptRenderer(),
            logger=logger if logger is not None else FakeLogger(),
        )

    def test_logs_chat_failure_with_exception_details(
        self, _pr_id: PullRequestId, _item: ReviewItem
    ) -> None:
        mock_chat_port = MagicMock()
        mock_chat_port.send.side_effect = RuntimeError("LLM connection timeout")
        logger = FakeLogger()
        service = self._build_service(mock_chat_port, logger)

        service.prepare(_pr_id, _item)

        assert logger.calls == [
            (
                "warning",
                (
                    "Sub-agent issue content preparation failed for item "
                    "item-1 on owner/repo#42: LLM connection timeout"
                ),
            )
        ]

    def test_prepares_content_from_domain_values(
        self, _pr_id: PullRequestId, _item: ReviewItem
    ) -> None:
        mock_chat_port = MagicMock()
        mock_chat_port.send.return_value = (
            '{"title": "Domain Title", "body": "Domain Body"}'
        )
        service = self._build_service(mock_chat_port)

        content = service.prepare(_pr_id, _item)

        assert content.title == "Domain Title"
        assert content.body == "Domain Body"
