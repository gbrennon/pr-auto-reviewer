"""TurnParserService — parse a single LLM conversation turn into a TurnParseResult."""

from __future__ import annotations

import html
import json
import re
from typing import Any, ClassVar

from pr_auto_reviewer.application.dtos.requests.parse_review_turn_request import (
    ParseReviewTurnRequest,
)
from pr_auto_reviewer.application.dtos.responses.parse_review_turn_response import (
    ParseReviewTurnResponse,
)
from pr_auto_reviewer.application.ports.inbound.parse_review_turn_port import (
    ParseReviewTurnPort,
)
from pr_auto_reviewer.application.ports.outbound.response_parser_port import (
    ResponseParserPort,
)
from pr_auto_reviewer.domain.exceptions.review_verdict_error import (
    ReviewVerdictError,
)
from pr_auto_reviewer.domain.value_objects.review_verdict import ReviewVerdict
from pr_auto_reviewer.domain.value_objects.tool_call import ToolCall
from pr_auto_reviewer.domain.value_objects.turn_kind import TurnKind
from pr_auto_reviewer.domain.value_objects.turn_parse_result import TurnParseResult


class TurnParserService(ParseReviewTurnPort):
    """Parse a raw LLM response into a structured TurnParseResult.

    Extracts item dicts via ``ResponseParserPort.parse_items()`` and
    metadata (verdict, reason, summary, suggestions, praise) from JSON
    blocks. Does NOT validate items against disk — that is the caller's
    responsibility.
    """

    class _CollectionNormalizer:
        """Validate and normalize suggestion or praise collections."""

        def normalize(
            self, raw: list[Any], label: str,
        ) -> list[dict[str, str]]:
            """Normalize every collection entry."""
            return [self._normalize_entry(entry, label) for entry in raw]

        def _normalize_entry(
            self, entry: Any, label: str,
        ) -> dict[str, str]:
            values, description = self._entry_values(entry, label)
            if not description:
                raise ReviewVerdictError(
                    f"Each {label} entry must have a non-empty description."
                )
            current_code, suggested_fix = self._code_values(values, label)
            return {
                "file": str(
                    values.get("file") or values.get("file_path") or ""
                ),
                "line": str(values.get("line") or ""),
                "description": description,
                "current_code": current_code,
                "suggested_fix": suggested_fix,
            }

        def _entry_values(
            self, entry: Any, label: str,
        ) -> tuple[dict[str, Any], str]:
            if isinstance(entry, str):
                return {}, entry.strip()
            if not isinstance(entry, dict):
                raise ReviewVerdictError(
                    f"Each {label} entry must be a string or object."
                )
            description = entry.get("description")
            if not isinstance(description, str):
                raise ReviewVerdictError(
                    f"Each {label} entry must supply a string description."
                )
            return entry, description.strip()

        def _code_values(
            self, values: dict[str, Any], label: str,
        ) -> tuple[str, str]:
            current_code = values.get(
                "current_code", values.get("current", "")
            )
            suggested_fix = values.get(
                "suggested_fix", values.get("suggested_code", "")
            )
            if not isinstance(current_code, str) or not isinstance(
                suggested_fix, str
            ):
                raise ReviewVerdictError(
                    f"Each {label} code field must be a string."
                )
            return current_code, suggested_fix

    class _MetadataParser:
        """Validate the strict review envelope and its collections."""

        def __init__(
            self,
            parser: ResponseParserPort,
            normalizer: TurnParserService._CollectionNormalizer,
        ) -> None:
            self._parser = parser
            self._normalizer = normalizer

        def parse(
            self, target: dict[str, Any],
        ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
            """Parse and validate one review envelope."""
            verdict = self._verdict(target)
            reason = self._required_text(
                target,
                "reason",
                "Review output must contain a non-empty explicit reason.",
            )
            summary = self._required_text(
                target,
                "summary",
                "Review output must contain a non-empty explicit summary.",
            )
            raw_items = self._provided_collection(
                target, ("items", "issues", "findings"), "findings"
            )
            raw_suggestions = self._provided_collection(
                target,
                ("suggestions", "recommendations", "improvements", "recommended"),
                "suggestions",
            )
            raw_praise = self._provided_collection(
                target, ("praise", "strengths", "positives"), "praise"
            )
            items = self._normalize_items(raw_items)
            metadata = {
                "verdict": verdict.value,
                "reason": reason,
                "summary": summary,
                "suggestions": self._normalizer.normalize(
                    raw_suggestions, "suggestions"
                ),
                "praise": self._normalizer.normalize(raw_praise, "praise"),
            }
            return items, metadata

        def _verdict(self, target: dict[str, Any]) -> ReviewVerdict:
            verdict = ReviewVerdict.coerce(target.get("verdict"))
            if verdict is None or (
                verdict is not ReviewVerdict.APPROVED
                and verdict is not ReviewVerdict.CHANGES_REQUESTED
            ):
                raise ReviewVerdictError(
                    "Review output must contain an explicit APPROVED or "
                    "CHANGES_REQUESTED verdict."
                )
            return verdict

        def _required_text(
            self, target: dict[str, Any], field: str, message: str,
        ) -> str:
            value = target.get(field)
            if not isinstance(value, str) or not value.strip():
                raise ReviewVerdictError(message)
            return value.strip()

        def _provided_collection(
            self,
            data: dict[str, Any],
            keys: tuple[str, ...],
            label: str,
        ) -> list[Any]:
            supplied = [key for key in keys if key in data]
            if len(supplied) != 1 or not isinstance(data[supplied[0]], list):
                raise ReviewVerdictError(
                    f"Review output must supply exactly one list-valued "
                    f"{label} collection."
                )
            return data[supplied[0]]

        def _normalize_items(
            self, raw: list[Any],
        ) -> list[dict[str, Any]]:
            normalized: list[dict[str, Any]] = []
            for entry in raw:
                if not isinstance(entry, dict):
                    raise ReviewVerdictError(
                        "Each review item must be an object."
                    )
                normalized.append(self._parser.normalize_item_dict(entry))
            return normalized

    class _JsonResponseParser:
        """Select the most relevant JSON object from a model response."""

        def __init__(self, parser: ResponseParserPort) -> None:
            self._parser = parser

        def parse(self, content: str) -> Any:
            """Parse JSON directly, then search mixed response text."""
            sanitized = self._parser.sanitize_json_literals(content)
            try:
                return json.loads(sanitized)
            except json.JSONDecodeError:
                return self._fallback(sanitized)

        def _fallback(self, content: str) -> Any:
            candidates = self._json_objects(content)
            verdict = self._last_verdict(candidates)
            if verdict is not None:
                return verdict
            if candidates:
                return candidates[0]
            return None

        def _last_verdict(
            self, candidates: list[dict[str, Any]],
        ) -> dict[str, Any] | None:
            for candidate in reversed(candidates):
                if self._contains_verdict(candidate):
                    return candidate
            return None

        @staticmethod
        def _json_objects(content: str) -> list[dict[str, Any]]:
            decoder = json.JSONDecoder()
            objects: list[dict[str, Any]] = []
            for index, character in enumerate(content):
                if character != "{":
                    continue
                try:
                    value, _ = decoder.raw_decode(content[index:])
                except json.JSONDecodeError:
                    continue
                if isinstance(value, dict):
                    objects.append(value)
            return objects

        @staticmethod
        def _contains_verdict(candidate: dict[str, Any]) -> bool:
            return any(
                key in candidate
                for key in ("verdict", "issues", "findings", "items")
            )

    class _ContentParser:
        """Parse tool calls and strict verdict envelopes."""

        _XML_TOOL_CALL: ClassVar[re.Pattern[str]] = re.compile(
            r"<tool_call>\s*<function=(?P<action>[^>\s]+)>"
            r"(?P<body>.*?)</function>\s*</tool_call>",
            re.IGNORECASE | re.DOTALL,
        )

        _XML_PARAMETER: ClassVar[re.Pattern[str]] = re.compile(
            r"<parameter\s*=\s*(?P<name>[^>\s]+)>\s*"
            r"(?P<value>.*?)\s*</parameter>",
            re.IGNORECASE | re.DOTALL,
        )

        _DICT_ARG_KEYS: ClassVar[dict[str, list[str]]] = {
            "read_file": ["file", "file_path"],
            "list_directory": ["path", "directory_path"],
            "search_codebase": ["pattern"],
            "run_git": ["command"],
            "run_snippet": ["snippet", "code"],
        }
        _METADATA_KEYS: ClassVar[tuple[str, ...]] = (
            "verdict",
            "reason",
            "summary",
            "items",
            "issues",
            "findings",
            "suggestions",
            "recommendations",
            "improvements",
            "recommended",
            "praise",
            "strengths",
            "positives",
        )

        def __init__(
            self,
            parser: ResponseParserPort,
            json_parser: TurnParserService._JsonResponseParser,
            metadata_parser: TurnParserService._MetadataParser,
        ) -> None:
            self._parser = parser
            self._json_parser = json_parser
            self._metadata_parser = metadata_parser

        def parse(self, content: str) -> TurnParseResult:
            """Parse one response into a tool, verdict, or failure result."""
            xml_tool = self._xml_tool(content)
            extracted_items = self._parse_items(content)
            if extracted_items is None:
                return xml_tool or TurnParseResult(kind=TurnKind.UNPARSEABLE)
            parsed = self._json_parser.parse(content)
            target = self._target(parsed)
            tool_result = self._tool_result(target)
            if tool_result is not None:
                return tool_result
            verdict_result = self._structured_verdict(target)
            if verdict_result is not None:
                return verdict_result
            fallback = self._fallback(content, parsed, extracted_items)
            if fallback.kind != TurnKind.UNPARSEABLE:
                return fallback
            return xml_tool or fallback


        def _xml_tool(self, content: str) -> TurnParseResult | None:
            """Parse the XML-like tool-call format emitted by some models."""
            match = self._XML_TOOL_CALL.search(content)
            if match is None:
                return None
            action = html.unescape(match.group("action")).strip()
            parameters = {
                html.unescape(name).strip(): html.unescape(value).strip()
                for name, value in self._XML_PARAMETER.findall(match.group("body"))
            }
            if "args" in parameters:
                target = {"action": action, "args": parameters["args"]}
            else:
                target = {"action": action, "args": parameters}
            return self._tool_result(target)

        def _parse_items(
            self, content: str,
        ) -> list[dict[str, Any]] | None:
            try:
                return self._parser.parse_items(content)
            except (ReviewVerdictError, ValueError):
                return None

        def _target(self, parsed: Any) -> Any:
            if isinstance(parsed, dict):
                data = parsed.get("data")
                if isinstance(data, dict):
                    return data
            return parsed

        def _tool_result(self, target: Any) -> TurnParseResult | None:
            if not isinstance(target, dict) or "action" not in target:
                return None
            action = str(target["action"])
            arguments: dict[str, Any] = {
                "args": self._tool_arguments(action, target)
            }
            line_range = target.get("line_range")
            if action == "read_file" and isinstance(line_range, list):
                arguments["line_range"] = line_range
            return TurnParseResult(
                kind=TurnKind.TOOL_CALL,
                tool_call=ToolCall(tool_name=action, arguments=arguments),
            )

        def _tool_arguments(
            self, action: str, target: dict[str, Any],
        ) -> str:
            raw_args = target.get("args", "")
            if isinstance(raw_args, list):
                return " ".join(str(argument) for argument in raw_args)
            if isinstance(raw_args, dict):
                return self._extract_dict_args(action, raw_args)
            return str(raw_args)

        def _extract_dict_args(
            self, action: str, raw_args: dict[str, Any],
        ) -> str:
            for key in self._DICT_ARG_KEYS.get(action, []):
                if key in raw_args:
                    return str(raw_args[key])
            for fallback in (
                "command",
                "path",
                "pattern",
                "file",
                "file_path",
                "directory_path",
                "query",
                "snippet",
                "code",
            ):
                if fallback in raw_args:
                    return str(raw_args[fallback])
            return str(raw_args)

        def _structured_verdict(
            self, target: Any,
        ) -> TurnParseResult | None:
            if not isinstance(target, dict) or not self._has_metadata(target):
                return None
            try:
                raw_items, metadata = self._metadata_parser.parse(target)
            except ReviewVerdictError:
                return TurnParseResult(kind=TurnKind.UNPARSEABLE)
            return TurnParseResult(
                kind=TurnKind.VERDICT,
                raw_items=raw_items,
                metadata=metadata,
            )

        def _has_metadata(self, target: dict[str, Any]) -> bool:
            return any(key in target for key in self._METADATA_KEYS)

        def _fallback(
            self,
            content: str,
            parsed: Any,
            extracted_items: list[dict[str, Any]],
        ) -> TurnParseResult:
            if isinstance(parsed, list):
                return TurnParseResult(kind=TurnKind.UNPARSEABLE)
            try:
                raw_items, metadata = self._extract_verdict_metadata(
                    content, extracted_items
                )
            except (ReviewVerdictError, ValueError):
                return TurnParseResult(kind=TurnKind.UNPARSEABLE)
            return TurnParseResult(
                kind=TurnKind.VERDICT,
                raw_items=raw_items,
                metadata=metadata,
            )

        def _extract_verdict_metadata(
            self,
            content: str,
            raw_items: list[dict[str, Any]],
        ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
            parsed = self._json_parser.parse(content)
            if isinstance(parsed, dict):
                target = self._target(parsed)
                if isinstance(target, dict):
                    return self._metadata_parser.parse(target)
            if isinstance(parsed, list):
                raise ReviewVerdictError(
                    "A list of findings is not a completed review envelope."
                )
            return self._extract_verdict_from_markdown(content, raw_items)

        def _extract_verdict_from_markdown(
            self,
            content: str,
            raw_items: list[dict[str, Any]],
        ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
            if not self._has_required_sections(content):
                raise ReviewVerdictError(
                    "Markdown review output must contain explicit collections."
                )
            verdict = self._parser.extract_verdict_md(content)
            reason_match = re.search(
                r"(?im)^\s*(?:\*\*Reason:\s*\*\*|Reason:)\s*(.+)$",
                content,
            )
            summary_match = re.search(
                r"(?is)^##\s*Summary\s*\n(.*?)(?=^##\s|\Z)",
                content,
                re.MULTILINE,
            )
            reason = reason_match.group(1).strip() if reason_match else ""
            summary = summary_match.group(1).strip() if summary_match else ""
            target = {
                "verdict": verdict.value,
                "reason": reason,
                "summary": summary,
                "items": raw_items,
                "suggestions": self._parser.parse_prose_recommendations(content),
                "praise": self._parser.parse_prose_praise(content),
            }
            return self._metadata_parser.parse(target)

        @staticmethod
        def _has_required_sections(content: str) -> bool:
            required_sections = (
                r"(?im)^##\s+(?:Items|Issues|Findings)\b",
                r"(?im)^##\s+Suggestions\b",
                r"(?im)^##\s+Praise\b",
            )
            return all(
                re.search(section, content) is not None
                for section in required_sections
            )

    def __init__(self, parser: ResponseParserPort) -> None:
        normalizer = self._CollectionNormalizer()
        metadata_parser = self._MetadataParser(parser, normalizer)
        json_parser = self._JsonResponseParser(parser)
        self._content_parser = self._ContentParser(
            parser, json_parser, metadata_parser
        )

    def execute(
        self, request: ParseReviewTurnRequest,
    ) -> ParseReviewTurnResponse:
        """Parse raw content into a primitive response DTO."""
        result = self._parse(request.content)
        tool_call = result.tool_call
        return ParseReviewTurnResponse(
            kind=result.kind.value,
            tool_name=tool_call.tool_name if tool_call is not None else None,
            tool_arguments=(
                tool_call.arguments if tool_call is not None else None
            ),
            raw_items=(
                tuple(result.raw_items)
                if result.raw_items is not None else None
            ),
            metadata=result.metadata,
        )

    def _parse(self, content: str) -> TurnParseResult:
        """Parse content through the class-based parser."""
        return self._content_parser.parse(content)