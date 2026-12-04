"""Application-layer tests for IssueContentPreparerService."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from pr_auto_reviewer.application.dtos.requests.prepare_issue_content_request import (
    PrepareIssueContentRequest,
)
from pr_auto_reviewer.application.serializers.issue_body_builder import (
    IssueBodyBuilder,
)
from pr_auto_reviewer.application.services.issue_content_preparation_service import (
    IssueContentPreparationService,
)
from pr_auto_reviewer.application.services.issue_content_preparer_service import (
    IssueContentPreparerService,
)
from pr_auto_reviewer.domain.entities.review_item import ReviewItem
from pr_auto_reviewer.domain.value_objects.issue_category import IssueCategory
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity
from pr_auto_reviewer.domain.value_objects.issue_content import IssueContent
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId
from tests.fakes import FakeConversationPromptRenderer
from tests.fakes.fake_logger import FakeLogger


class TestIssueContentPreparerService:

    @staticmethod
    def _build_preparation(
        mock_chat_port: MagicMock, logger: FakeLogger | None = None
    ) -> IssueContentPreparationService:
        return IssueContentPreparationService(
            chat_port=mock_chat_port,
            issue_body_builder=IssueBodyBuilder(),
            prompt_renderer=FakeConversationPromptRenderer(),
            logger=logger if logger is not None else FakeLogger(),
        )

    def test_prepares_content_from_valid_json_response(
        self, _pr_id: PullRequestId, _item: ReviewItem
    ) -> None:
        mock_chat_port = MagicMock()
        mock_chat_port.send.return_value = (
            '{"title": "Decouple Service", "body": "## Problem\\nTight coupling\\n\\n## Rationale\\nTestability\\n\\n## Acceptance Criteria\\n- Port created"}'
        )

        service = IssueContentPreparerService(
            self._build_preparation(mock_chat_port)
        )

        content = service.execute(
            PrepareIssueContentRequest(
                repository=_pr_id.repository,
                pull_request_number=_pr_id.number,
                item_id=_item.id,
                severity=_item.severity.value,
                category=_item.category.value,
                file_path=_item.file_path,
                description=_item.description,
            )
        )

        assert content.title == "Decouple Service"
        assert "## Problem" in content.body
        assert "## Acceptance Criteria" in content.body
        mock_chat_port.send.assert_called_once()

    def test_prepares_content_from_markdown_fenced_json(
        self, _pr_id: PullRequestId, _item: ReviewItem
    ) -> None:
        mock_chat_port = MagicMock()
        mock_chat_port.send.return_value = (
            "Here is the issue:\n```json\n"
            '{"title": "Fenced Title", "body": "## Problem\\nFenced Body"}\n'
            "```\nHope this helps!"
        )

        service = IssueContentPreparerService(
            self._build_preparation(mock_chat_port)
        )

        content = service.execute(
            PrepareIssueContentRequest(
                repository=_pr_id.repository,
                pull_request_number=_pr_id.number,
                item_id=_item.id,
                severity=_item.severity.value,
                category=_item.category.value,
                file_path=_item.file_path,
                description=_item.description,
            )
        )

        assert content.title == "Fenced Title"
        assert content.body == "## Problem\nFenced Body"

    def test_falls_back_on_empty_response(
        self, _pr_id: PullRequestId, _item: ReviewItem
    ) -> None:
        mock_chat_port = MagicMock()
        mock_chat_port.send.return_value = ""

        service = IssueContentPreparerService(
            self._build_preparation(mock_chat_port)
        )

        content = service.execute(
            PrepareIssueContentRequest(
                repository=_pr_id.repository,
                pull_request_number=_pr_id.number,
                item_id=_item.id,
                severity=_item.severity.value,
                category=_item.category.value,
                file_path=_item.file_path,
                description=_item.description,
            )
        )

        assert content.title.startswith("[MAJOR] bug:")
        assert "Null check missing" in content.body

    def test_falls_back_on_unparseable_prose(
        self, _pr_id: PullRequestId, _item: ReviewItem
    ) -> None:
        mock_chat_port = MagicMock()
        mock_chat_port.send.return_value = "Sorry, I cannot format this as JSON."

        service = IssueContentPreparerService(
            self._build_preparation(mock_chat_port)
        )

        content = service.execute(
            PrepareIssueContentRequest(
                repository=_pr_id.repository,
                pull_request_number=_pr_id.number,
                item_id=_item.id,
                severity=_item.severity.value,
                category=_item.category.value,
                file_path=_item.file_path,
                description=_item.description,
            )
        )

        assert content.title.startswith("[MAJOR] bug:")
        assert "Null check missing" in content.body

    def test_falls_back_on_chat_port_exception(
        self, _pr_id: PullRequestId, _item: ReviewItem
    ) -> None:
        mock_chat_port = MagicMock()
        mock_chat_port.send.side_effect = RuntimeError("LLM connection timeout")

        service = IssueContentPreparerService(
            self._build_preparation(mock_chat_port)
        )

        content = service.execute(
            PrepareIssueContentRequest(
                repository=_pr_id.repository,
                pull_request_number=_pr_id.number,
                item_id=_item.id,
                severity=_item.severity.value,
                category=_item.category.value,
                file_path=_item.file_path,
                description=_item.description,
            )
        )

        assert content.title.startswith("[MAJOR] bug:")
        assert "Null check missing" in content.body

    def test_falls_back_on_empty_title_or_body(
        self, _pr_id: PullRequestId, _item: ReviewItem
    ) -> None:
        mock_chat_port = MagicMock()
        mock_chat_port.send.return_value = '{"title": "", "body": "   "}'

        service = IssueContentPreparerService(
            self._build_preparation(mock_chat_port)
        )

        content = service.execute(
            PrepareIssueContentRequest(
                repository=_pr_id.repository,
                pull_request_number=_pr_id.number,
                item_id=_item.id,
                severity=_item.severity.value,
                category=_item.category.value,
                file_path=_item.file_path,
                description=_item.description,
            )
        )

        assert content.title.startswith("[MAJOR] bug:")
        assert "Null check missing" in content.body

    def test_falls_back_on_non_dict_json(
        self, _pr_id: PullRequestId, _item: ReviewItem
    ) -> None:
        mock_chat_port = MagicMock()
        mock_chat_port.send.return_value = '["title", "body"]'

        service = IssueContentPreparerService(
            self._build_preparation(mock_chat_port)
        )

        content = service.execute(
            PrepareIssueContentRequest(
                repository=_pr_id.repository,
                pull_request_number=_pr_id.number,
                item_id=_item.id,
                severity=_item.severity.value,
                category=_item.category.value,
                file_path=_item.file_path,
                description=_item.description,
            )
        )

        assert content.title.startswith("[MAJOR] bug:")

    def test_handles_escaped_quotes_and_nested_braces_in_strings(
        self, _pr_id: PullRequestId, _item: ReviewItem
    ) -> None:
        mock_chat_port = MagicMock()
        mock_chat_port.send.return_value = (
            '{"title": "Handle \\"quotes\\" and {braces}", '
            '"body": "## Problem\\nNested {data} with \\"escapes\\""}'
        )

        service = IssueContentPreparerService(
            self._build_preparation(mock_chat_port)
        )

        content = service.execute(
            PrepareIssueContentRequest(
                repository=_pr_id.repository,
                pull_request_number=_pr_id.number,
                item_id=_item.id,
                severity=_item.severity.value,
                category=_item.category.value,
                file_path=_item.file_path,
                description=_item.description,
            )
        )

        assert content.title == 'Handle "quotes" and {braces}'
        assert 'Nested {data} with "escapes"' in content.body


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

    def test_execute_delegates_to_domain_content_preparation(
        self, _pr_id: PullRequestId, _item: ReviewItem
    ) -> None:
        preparation = MagicMock()
        preparation.prepare.return_value = IssueContent(
            title="Prepared Title", body="Prepared Body"
        )
        service = IssueContentPreparerService(preparation)

        result = service.execute(
            PrepareIssueContentRequest(
                repository=_pr_id.repository,
                pull_request_number=_pr_id.number,
                item_id=_item.id,
                severity=_item.severity.value,
                category=_item.category.value,
                file_path=_item.file_path,
                description=_item.description,
            )
        )

        assert result.title == "Prepared Title"
        assert result.body == "Prepared Body"
        preparation.prepare.assert_called_once()
        prepared_pr_id, prepared_item = preparation.prepare.call_args.args
        assert prepared_pr_id == _pr_id
        assert prepared_item.id == _item.id
