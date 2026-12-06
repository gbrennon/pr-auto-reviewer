"""IssueContentPreparationService — prepares domain issue content via an LLM."""

from __future__ import annotations

import json
import re
from typing import Any

from pr_auto_reviewer.application.ports.outbound.agent_chat_port import (
    AgentChatPort,
)
from pr_auto_reviewer.application.ports.outbound.conversation_prompt_renderer_port import (
    ConversationPromptRendererPort,
)
from pr_auto_reviewer.application.ports.outbound.issue_content_preparation_port import (
    IssueContentPreparationPort,
)
from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.exceptions import LlmUnavailableError
from pr_auto_reviewer.domain.exceptions.review_budget_exhausted_error import (
    ReviewBudgetExhaustedError,
)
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


class IssueContentPreparationService(IssueContentPreparationPort):
    """Prepare structured issue title and body for a domain review finding.

    Delegates to a sub-agent conversation to generate an issue title and
    markdown body with Problem, Rationale, and Acceptance Criteria. Falls
    back to deterministic issue body generation if the model call fails
    or returns unparseable content.
    """

    def __init__(
        self,
        chat_port: AgentChatPort,
        prompt_renderer: ConversationPromptRendererPort,
        logger: LoggerPort,
    ) -> None:
        self._chat_port = chat_port
        self._prompt_renderer = prompt_renderer
        self._logger = logger

    def prepare(self, pr_id: PullRequestId, finding: ReviewFinding) -> IssueContent:
        """Prepare tracker issue content for domain values."""
        messages = self._build_messages(finding, pr_id)
        return self._prepare_content(messages, pr_id, finding)
    def _depth_delta(self, char: str) -> int:
        if char == "{":
            return 1
        if char == "}":
            return -1
        return 0

    def _extract_content_from_payload(
        self,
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

    def _extract_outermost_json(self, text: str) -> str | None:
        fence_match = re.search(
            r"```(?:json)?\s*([\s\S]*?)\s*```", text, re.IGNORECASE,
        )
        candidates = [fence_match.group(1).strip()] if fence_match else []
        candidates.append(text)
        for candidate in candidates:
            parsed = self._find_balanced_json(candidate)
            if parsed is not None:
                return parsed
        return None

    def _find_balanced_json(self, candidate: str) -> str | None:
        try:
            json.loads(candidate)
            return candidate
        except json.JSONDecodeError:
            pass

        start = candidate.find("{")
        if start == -1:
            return None

        end = self._find_matching_brace_index(candidate, start)
        if end == -1:
            return None

        substring = candidate[start : end + 1]
        try:
            json.loads(substring)
            return substring
        except json.JSONDecodeError:
            return None

    def _find_matching_brace_index(self, text: str, start: int) -> int:
        depth = 0
        in_string = False
        escape = False
        for i in range(start, len(text)):
            char = text[i]
            in_string, escape, is_literal = self._track_string_state(
                char, in_string, escape
            )
            if is_literal:
                continue
            depth += self._depth_delta(char)
            if depth == 0 and char == "}":
                return i
        return -1

    def _parse_issue_content(self, raw_response: str) -> IssueContent | None:
        raw_json = self._extract_outermost_json(raw_response)
        if raw_json is None:
            return None
        try:
            payload: Any = json.loads(raw_json)
        except json.JSONDecodeError:
            return None
        if not isinstance(payload, dict):
            return None
        return self._extract_content_from_payload(payload)

    def _track_string_state(
        self,
        char: str,
        in_string: bool,
        escape: bool,
    ) -> tuple[bool, bool, bool]:
        if escape:
            return in_string, False, True
        if char == "\\":
            return in_string, True, True
        if char == '"':
            return not in_string, False, True
        return in_string, False, in_string

    def _build_fallback(
        self, pr_id: PullRequestId, finding: ReviewFinding
    ) -> IssueContent:
        title = (
            f"[{finding.severity.upper()}] {finding.category}: "
            f"{self._truncate_on_boundary(finding.description, 80)}"
        )
        location = (
            f"`{finding.file_path}`"
            if finding.file_path
            else "_(no specific file)_"
        )
        body_parts = [
            f"## Review Item {finding.id} from {pr_id}\n",
            f"- **Severity:** {finding.severity.upper()}",
            f"- **Category:** {finding.category}",
            f"- **File:** {location}\n",
            f"{finding.description}\n",
        ]
        if finding.current_code:
            body_parts.append(
                "### Current Code\n```\n"
                + finding.current_code
                + "\n```\n"
            )
        if finding.suggested_fix:
            body_parts.append(
                "### Suggested Fix\n```\n"
                + finding.suggested_fix
                + "\n```\n"
            )
        return IssueContent(title=title, body="\n".join(body_parts))

    def _build_messages(
        self, item: ReviewFinding, pr_id: PullRequestId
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
        item: ReviewFinding,
    ) -> IssueContent:
        try:
            raw_response = self._chat_port.send(
                messages, purpose=ConversationPurpose.ISSUE_CONTENT
            )
        except (
            LlmUnavailableError,
            ReviewBudgetExhaustedError,
            RuntimeError,
        ) as error:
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

    def _truncate_on_boundary(
        self, text: str, limit: int
    ) -> str:
        """Clip text to a sentence or word boundary."""
        if len(text) <= limit:
            return text
        window = text[:limit]
        sentence_end = max(
            window.rfind(marker) for marker in (". ", "! ", "? ")
        )
        if sentence_end > limit // 2:
            return window[: sentence_end + 1].rstrip()
        word_end = window.rfind(" ")
        if word_end > limit // 2:
            return window[:word_end].rstrip() + "…"
        return window.rstrip() + "…"
