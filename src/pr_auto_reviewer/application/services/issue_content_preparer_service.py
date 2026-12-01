"""IssueContentPreparerService — prepares issue title and body via LLM sub-agent."""

from __future__ import annotations

import json
import re
from typing import Any

from pr_auto_reviewer.application.dtos.requests.prepare_issue_content_request import (
    PrepareIssueContentRequest,
)
from pr_auto_reviewer.application.dtos.responses.prepare_issue_content_response import (
    PrepareIssueContentResponse,
)
from pr_auto_reviewer.application.ports.inbound.prepare_issue_content_port import (
    PrepareIssueContentPort,
)
from pr_auto_reviewer.application.ports.outbound.agent_chat_port import (
    AgentChatPort,
)
from pr_auto_reviewer.application.ports.outbound.conversation_prompt_renderer_port import (
    ConversationPromptRendererPort,
)
from pr_auto_reviewer.application.ports.outbound.issue_content_preparation_port import (
    IssueContentPreparationPort,
)
from pr_auto_reviewer.application.serializers.issue_body_builder import (
    IssueBodyBuilder,
)
from pr_auto_reviewer.domain.entities.review_item import ReviewItem
from pr_auto_reviewer.domain.ports.logger_port import LoggerPort
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.conversation_prompt import (
    ConversationPrompt,
)
from pr_auto_reviewer.domain.value_objects.conversation_purpose import (
    ConversationPurpose,
)
from pr_auto_reviewer.domain.value_objects.issue_content import IssueContent
from pr_auto_reviewer.domain.value_objects.pull_request_id import PullRequestId


class IssueContentPreparerService(PrepareIssueContentPort, IssueContentPreparationPort):
    """Prepares structured issue title and body for a review item.

    Delegates to a sub-agent conversation to generate an issue title and
    markdown body with Problem, Rationale, and Acceptance Criteria. Falls
    back to deterministic issue body generation if the model call fails
    or returns unparseable content.
    """

    def __init__(
        self,
        chat_port: AgentChatPort,
        issue_body_builder: IssueBodyBuilder,
        prompt_renderer: ConversationPromptRendererPort,
        logger: LoggerPort,
    ) -> None:
        self._chat_port = chat_port
        self._issue_body_builder = issue_body_builder
        self._prompt_renderer = prompt_renderer
        self._logger = logger

    def execute(
        self, request: PrepareIssueContentRequest
    ) -> PrepareIssueContentResponse:
        """Prepare tracker issue content for primitive request data."""
        pr_id = PullRequestId(
            repository=request.repository,
            number=request.pull_request_number,
        )
        item = self._build_item(request)
        messages = self._build_messages(item, pr_id)
        content = self._prepare_content(messages, pr_id, item)
        return self._to_response(content)
    def prepare(self, pr_id: PullRequestId, item: ReviewItem) -> IssueContent:
        """Prepare tracker issue content for domain values."""
        messages = self._build_messages(item, pr_id)
        return self._prepare_content(messages, pr_id, item)

    @staticmethod
    def _build_item(request: PrepareIssueContentRequest) -> ReviewItem:
        return ReviewItem(
            id=request.item_id,
            severity=request.severity,
            category=request.category,
            file_path=request.file_path,
            description=request.description,
            line=request.line,
            current_code=request.current_code,
            suggested_fix=request.suggested_fix,
            root_cause=request.root_cause,
            reproduction=request.reproduction,
            acceptance_criteria=request.acceptance_criteria,
            detection_method=request.detection_method,
            status=request.status,
            status_explanation=request.status_explanation,
        )

    def _build_messages(
        self, item: ReviewItem, pr_id: PullRequestId
    ) -> list[ConversationMessage]:
        return [
            self._prompt_renderer.render(
                ConversationPrompt.ISSUE_CONTENT_SYSTEM,
                {},
            ),
            self._prompt_renderer.render(
                ConversationPrompt.ISSUE_CONTENT_USER,
                {
                    "description": item.description,
                    "file_path": item.file_path or "",
                    "category": item.category.value,
                    "severity": item.severity.value,
                    "pr_identifier": str(pr_id),
                },
            ),
        ]

    def _prepare_content(
        self,
        messages: list[ConversationMessage],
        pr_id: PullRequestId,
        item: ReviewItem,
    ) -> IssueContent:
        try:
            raw_response = self._chat_port.send(
                messages, purpose=ConversationPurpose.ISSUE_CONTENT
            )
        except Exception as error:
            self._logger.warning(
                f"Sub-agent issue content preparation failed for item "
                f"{item.id} on {pr_id}: {error}"
            )
            return self._build_fallback(pr_id, item)

        if not raw_response:
            return self._build_fallback(pr_id, item)
        parsed_content = self._parse_issue_content(raw_response)
        if parsed_content is None:
            return self._build_fallback(pr_id, item)
        return parsed_content

    @staticmethod
    def _to_response(content: IssueContent) -> PrepareIssueContentResponse:
        return PrepareIssueContentResponse(
            title=content.title,
            body=content.body,
        )

    def _build_fallback(
        self, pr_id: PullRequestId, item: ReviewItem
    ) -> IssueContent:
        title, body = self._issue_body_builder.build(pr_id, item)
        return IssueContent(title=title, body=body)

    @classmethod
    def _parse_issue_content(cls, raw_response: str) -> IssueContent | None:
        raw_json = cls._extract_outermost_json(raw_response)
        if raw_json is None:
            return None
        try:
            payload: Any = json.loads(raw_json)
        except json.JSONDecodeError:
            return None
        if not isinstance(payload, dict):
            return None
        return cls._extract_content_from_payload(payload)

    @staticmethod
    def _extract_content_from_payload(
        payload: dict[str, Any],
    ) -> IssueContent | None:
        title = payload.get("title")
        body = payload.get("body")
        if not isinstance(title, str) or not isinstance(body, str):
            return None
        stripped_title = title.strip()
        stripped_body = body.strip()
        if not stripped_title or not stripped_body:
            return None
        return IssueContent(title=stripped_title, body=stripped_body)

    @classmethod
    def _extract_outermost_json(cls, text: str) -> str | None:
        fence_match = re.search(
            r"```(?:json)?\s*([\s\S]*?)\s*```", text, re.IGNORECASE,
        )
        candidates = [fence_match.group(1).strip()] if fence_match else []
        candidates.append(text)
        for candidate in candidates:
            parsed = cls._find_balanced_json(candidate)
            if parsed is not None:
                return parsed
        return None

    @classmethod
    def _find_balanced_json(cls, candidate: str) -> str | None:
        try:
            json.loads(candidate)
            return candidate
        except json.JSONDecodeError:
            pass

        start = candidate.find("{")
        if start == -1:
            return None

        end = cls._find_matching_brace_index(candidate, start)
        if end == -1:
            return None

        substring = candidate[start : end + 1]
        try:
            json.loads(substring)
            return substring
        except json.JSONDecodeError:
            return None

    @staticmethod
    def _find_matching_brace_index(text: str, start: int) -> int:
        depth = 0
        in_string = False
        escape = False
        for i in range(start, len(text)):
            char = text[i]
            in_string, escape, is_literal = (
                IssueContentPreparerService._track_string_state(
                    char, in_string, escape
                )
            )
            if is_literal:
                continue
            depth += IssueContentPreparerService._depth_delta(char)
            if depth == 0 and char == "}":
                return i
        return -1

    @staticmethod
    def _depth_delta(char: str) -> int:
        if char == "{":
            return 1
        if char == "}":
            return -1
        return 0

    @staticmethod
    def _track_string_state(
        char: str, in_string: bool, escape: bool
    ) -> tuple[bool, bool, bool]:
        if escape:
            return in_string, False, True
        if char == "\\":
            return in_string, True, True
        if char == '"':
            return not in_string, False, True
        return in_string, False, in_string
