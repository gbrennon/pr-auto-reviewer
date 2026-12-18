"""Tests for the shared OpenAI-compatible streaming chat client."""

from __future__ import annotations

import json
import logging
from typing import Any
from unittest.mock import patch

import pytest
import requests

from pr_auto_reviewer.application.services.review_telemetry import ReviewTelemetry
from pr_auto_reviewer.domain.exceptions.llm_unavailable_error import (
    LlmUnavailableError,
)
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.infrastructure.llm.chat_client_settings import (
    ChatClientSettings,
)
from pr_auto_reviewer.infrastructure.llm.exploration_tool_service import (
    ExplorationToolService,
)
from pr_auto_reviewer.infrastructure.llm.openai_compatible_chat_client import (
    OpenAiCompatibleChatClient,
)
from tests.pr_auto_reviewer.application.services.fake_logger import FakeLoggerPort


class _FakeStreamingResponse:
    def __init__(self, lines: list[str]) -> None:
        self._lines = lines
        self.encoding: str | None = None

    def raise_for_status(self) -> None:
        return None

    def iter_lines(self, decode_unicode: bool = True) -> list[str]:
        return self._lines





class TestOpenAiCompatibleChatClient:
    @staticmethod
    def _messages_for_turns(turn_count: int) -> list[ConversationMessage]:
        messages: list[ConversationMessage] = [
            ConversationMessage(role="system", content="system"),
            ConversationMessage(role="user", content="request"),
        ]
        for index in range(turn_count):
            messages.extend(
                (
                    ConversationMessage(
                        role="assistant", content=f"assistant {index} " + "x" * 2000
                    ),
                    ConversationMessage(
                        role="user", content=f"result {index} " + "y" * 2000
                    ),
                )
            )
        return messages

    def test_send_preserves_review_evidence_across_ten_turns(self) -> None:
        payloads: list[dict[str, Any]] = []

        def fake_post(*_args: Any, **kwargs: Any) -> _FakeStreamingResponse:
            payloads.append(kwargs["json"])
            return _FakeStreamingResponse(["data: [DONE]"])

        messages = self._messages_for_turns(10)
        client = OpenAiCompatibleChatClient(
            ChatClientSettings(
                model="default",
                host="http://localhost:11434",
                timeout=120,
                max_retries=5,
                max_llm_calls=None,
                max_context_tokens=24_000,
            ),
            http_post=fake_post,
        )

        client.send(messages)

        contents = [message["content"] for message in payloads[0]["messages"]]
        assert any("result 0" in content for content in contents)
        assert any("result 9" in content for content in contents)

    def test_send_preserves_bounded_read_file_result(self, tmp_path) -> None:
        payloads: list[dict[str, Any]] = []
        large_file = tmp_path / "large.py"
        large_file.write_text("\n".join(f"line{index}" for index in range(5000)))
        read_result = ExplorationToolService(tmp_path).read_file("large.py")
        tool_result = json.dumps(read_result)

        def fake_post(*_args: Any, **kwargs: Any) -> _FakeStreamingResponse:
            payloads.append(kwargs["json"])
            return _FakeStreamingResponse(["data: [DONE]"])

        messages = [
            ConversationMessage(role="system", content="system"),
            ConversationMessage(role="user", content="request"),
            ConversationMessage(
                role="assistant", content='{"action":"read_file"}',
            ),
            ConversationMessage(role="user", content=tool_result),
        ]
        client = OpenAiCompatibleChatClient(
            ChatClientSettings(
                model="default",
                host="http://localhost:11434",
                timeout=120,
                max_retries=1,
                max_llm_calls=None,
                max_context_tokens=24_000,
            ),
            http_post=fake_post,
        )

        client.send(messages)

        contents = [message["content"] for message in payloads[0]["messages"]]
        tool_payload = next(
            json.loads(content)
            for content in contents
            if content.startswith("{") and '"content"' in content
        )
        assert tool_payload["content"] == read_result["content"]

    def test_send_bounds_large_review_context(self) -> None:
        payloads: list[dict[str, Any]] = []

        def fake_post(*_args: Any, **kwargs: Any) -> _FakeStreamingResponse:
            payloads.append(kwargs["json"])
            return _FakeStreamingResponse(["data: [DONE]"])

        messages = [
            ConversationMessage(role="system", content="system"),
            ConversationMessage(role="user", content="request"),
            *[
                message
                for index in range(30)
                for message in (
                    ConversationMessage(
                        role="assistant", content=f"assistant {index} " + "x" * 2000
                    ),
                    ConversationMessage(
                        role="user", content=f"result {index} " + "y" * 2000
                    ),
                )
            ],
        ]
        client = OpenAiCompatibleChatClient(
            ChatClientSettings(
                model="default",
                host="http://localhost:11434",
                timeout=120,
                max_retries=5,
                max_llm_calls=None,
                max_context_tokens=24_000,
            ),
            http_post=fake_post,
        )

        client.send(messages)

        sent_messages = payloads[0]["messages"]
        estimated_tokens = sum(
            max(1, (len(message["content"]) + 1) // 2) + 4
            for message in sent_messages
        )

        assert len(sent_messages) < len(messages)
        assert estimated_tokens <= 24_000

    def test_send_uses_one_v1_suffix_and_accumulates_sse_content(self) -> None:
        calls: list[tuple[str, dict[str, Any], bool]] = []
        lines = [
            'data: {"choices": [{"delta": {"content": "Hello "}}]}',
            'data: {"choices": [{"delta": {"content": "world"}}]}',
            "data: [DONE]",
        ]

        def fake_post(
            url: str,
            *,
            json: dict[str, Any],
            timeout: int,
            stream: bool,
        ) -> _FakeStreamingResponse:
            calls.append((url, json, stream))
            return _FakeStreamingResponse(lines)

        client = OpenAiCompatibleChatClient(
            ChatClientSettings(
                model="qwen3",
                host="http://localhost:11434/v1/",
                timeout=120,
                max_retries=5,
                max_llm_calls=None,
                max_context_tokens=24_000,
            ),
            http_post=fake_post,
        )

        result = client.send([ConversationMessage(role="user", content="hi")])

        assert result == "Hello world"
        assert calls[0][0] == "http://localhost:11434/v1/chat/completions"
        assert calls[0][1]["model"] == "qwen3"
        assert calls[0][2] is True

    def test_send_omits_model_when_not_configured(self) -> None:
        payloads: list[dict[str, Any]] = []

        def fake_post(*_args: Any, **kwargs: Any) -> _FakeStreamingResponse:
            payloads.append(kwargs["json"])
            return _FakeStreamingResponse(["data: [DONE]"])

        client = OpenAiCompatibleChatClient(
            ChatClientSettings(
                model="",
                host="http://localhost:11434",
                timeout=120,
                max_retries=1,
                max_llm_calls=None,
                max_context_tokens=24_000,
            ),
            http_post=fake_post,
        )

        client.send([ConversationMessage(role="user", content="hi")])

        assert "model" not in payloads[0]

    def test_unstructured_output_uses_configured_max_tokens(self) -> None:
        payloads: list[dict[str, Any]] = []

        def fake_post(*_args: Any, **kwargs: Any) -> _FakeStreamingResponse:
            payloads.append(kwargs["json"])
            return _FakeStreamingResponse(["data: [DONE]"])

        client = OpenAiCompatibleChatClient(
            ChatClientSettings(
                model="qwen3",
                host="http://localhost:11434",
                timeout=120,
                max_retries=1,
                max_llm_calls=None,
                max_context_tokens=24_000,
                max_output_tokens=1_234,
            ),
            http_post=fake_post,
        )

        client.send([ConversationMessage(role="user", content="return prose")])

        assert payloads[0]["max_tokens"] == 1_234
        assert "response_format" not in payloads[0]

    def test_structured_output_requests_json_object(self) -> None:
        payloads: list[dict[str, Any]] = []

        def fake_post(*_args: Any, **kwargs: Any) -> _FakeStreamingResponse:
            payloads.append(kwargs["json"])
            return _FakeStreamingResponse(["data: [DONE]"])

        client = OpenAiCompatibleChatClient(
            ChatClientSettings(
                model="qwen3",
                host="http://localhost:11434",
                timeout=120,
                max_retries=1,
                max_llm_calls=None,
                max_context_tokens=24_000,
                max_output_tokens=1_234,
            ),
            http_post=fake_post,
        )

        client.send(
            [ConversationMessage(role="user", content="return json")],
            structured_output=True,
        )

        response_format = payloads[0]["response_format"]
        assert payloads[0]["max_tokens"] == 1_234
        assert response_format["type"] == "json_object"
        assert response_format["schema"]["required"] == [
            "verdict",
            "reason",
            "summary",
            "items",
            "suggestions",
            "praise",
        ]
        assert response_format["schema"]["properties"]["items"]["items"][
            "required"
        ] == [
            "file",
            "severity",
            "category",
            "description",
            "current_code",
            "suggested_fix",
        ]

    def test_streaming_response_has_a_total_deadline(self) -> None:
        def fake_post(*_args: Any, **_kwargs: Any) -> _FakeStreamingResponse:
            return _FakeStreamingResponse(
                ['data: {"choices": [{"delta": {"content": "partial"}}]}']
            )

        client = OpenAiCompatibleChatClient(
            ChatClientSettings(
                model="default",
                host="http://localhost:11434",
                timeout=10,
                max_retries=1,
                max_llm_calls=None,
                max_context_tokens=24_000,
            ),
            http_post=fake_post,
        )

        with (
            patch(
                "time.monotonic",
                side_effect=[0.0, 11.0, 11.0],
            ),
            pytest.raises(LlmUnavailableError),
        ):
            client.send([ConversationMessage(role="user", content="hi")])

    def test_streaming_response_deadline_includes_request_setup(self) -> None:
        def fake_post(*_args: Any, **_kwargs: Any) -> _FakeStreamingResponse:
            return _FakeStreamingResponse(["data: [DONE]"])

        client = OpenAiCompatibleChatClient(
            ChatClientSettings(
                model="default",
                host="http://localhost:11434",
                timeout=10,
                max_retries=1,
                max_llm_calls=None,
                max_context_tokens=24_000,
            ),
            http_post=fake_post,
        )

        with (
            patch(
                "time.monotonic",
                side_effect=[0.0, 11.0, 11.0],
            ),
            pytest.raises(LlmUnavailableError),
        ):
            client.send([ConversationMessage(role="user", content="hi")])

    def test_send_falls_back_to_reasoning_content(self) -> None:
        lines = [
            ('data: {"choices": [{"delta": '
            '{"reasoning_content": "thinking"}}]}'),
            "data: [DONE]",
        ]

        def fake_post(*_args: Any, **_kwargs: Any) -> _FakeStreamingResponse:
            return _FakeStreamingResponse(lines)

        client = OpenAiCompatibleChatClient(
            ChatClientSettings(
                model="default",
                host="http://localhost:11434",
                timeout=120,
                max_retries=5,
                max_llm_calls=None,
                max_context_tokens=24_000,
            ),
            http_post=fake_post,
        )

        result = client.send([ConversationMessage(role="user", content="hi")])

        assert result == "thinking"

    def test_retry_telemetry_uses_each_http_attempt_duration(self) -> None:
        attempts = 0

        def fake_post(*_args: Any, **_kwargs: Any) -> _FakeStreamingResponse:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise requests.Timeout("temporary")
            return _FakeStreamingResponse(["data: [DONE]"])

        client = OpenAiCompatibleChatClient(
            ChatClientSettings(
                model="default",
                host="http://localhost:11434",
                timeout=10,
                max_retries=2,
                max_llm_calls=None,
                max_context_tokens=24_000,
            ),
            http_post=fake_post,
        )
        logger = FakeLoggerPort()
        client._telemetry = ReviewTelemetry(logger)
        client._sleep_backoff = lambda _attempt: None

        with patch("time.monotonic", side_effect=[0.0, 1.0, 2.0, 3.0, 4.0, 5.0]):
            assert client.send([ConversationMessage(role="user", content="hi")]) == ""

        messages = [
            message
            for level, message in logger.calls
            if level == "info" and "event=transport_attempt" in message
        ]
        assert len(messages) == 2
        assert "duration_seconds=1.000" in messages[0]
        assert "duration_seconds=2.000" in messages[1]

    def test_send_logs_http_error_status(self, caplog: Any) -> None:
        response = requests.Response()
        response.status_code = 400
        response.url = "http://localhost:11434/v1/chat/completions"

        def fake_post(*_args: Any, **_kwargs: Any) -> requests.Response:
            return response

        client = OpenAiCompatibleChatClient(
            ChatClientSettings(
                model="default",
                host="http://localhost:11434",
                timeout=120,
                max_retries=1,
                max_llm_calls=None,
                max_context_tokens=24_000,
            ),
            http_post=fake_post,
        )

        with caplog.at_level(logging.ERROR), pytest.raises(LlmUnavailableError):
            client.send([ConversationMessage(role="user", content="hi")])

        assert "HTTP 400" in caplog.text

    def test_send_bounds_history_before_http_dispatch(self) -> None:
        messages = [
            ConversationMessage(role="system", content="s" * 1000),
            ConversationMessage(role="user", content="u" * 1000),
        ]
        messages.extend(
            message
            for turn in range(20)
            for message in (
                ConversationMessage(
                    role="assistant",
                    content=f"assistant-{turn} " + "a" * 7000,
                ),
                ConversationMessage(
                    role="user",
                    content=f"tool-{turn} " + "r" * 7000,
                ),
            )
        )
        requests_seen: list[dict[str, Any]] = []

        def fake_post(
            _url: str,
            *,
            json: dict[str, Any],
            **_kwargs: Any,
        ) -> _FakeStreamingResponse:
            requests_seen.append(json)
            return _FakeStreamingResponse(
                ['data: {"choices": [{"delta": {"content": "ok"}}]}']
            )

        client = OpenAiCompatibleChatClient(
            ChatClientSettings(
                model="default",
                host="http://localhost:11434",
                timeout=120,
                max_retries=5,
                max_llm_calls=None,
                max_context_tokens=24_000,
            ),
            http_post=fake_post,
        )

        result = client.send(messages)

        sent_messages = requests_seen[0]["messages"]
        assert result == "ok"
        assert len(sent_messages) < len(messages)
        assert sent_messages[:2] == [
            {"role": "system", "content": "s" * 1000},
            {"role": "user", "content": "u" * 1000},
        ]
        assert "earlier messages omitted" in sent_messages[2]["content"]
        retained_messages = sent_messages[3:]
        assert retained_messages[0]["role"] == "assistant"
        assert all(
            retained_messages[index]["role"] != retained_messages[index + 1]["role"]
            for index in range(len(retained_messages) - 1)
        )
