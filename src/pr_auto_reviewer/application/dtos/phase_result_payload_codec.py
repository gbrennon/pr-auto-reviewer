"""Convert PhaseResult values to JSON-shaped application payloads."""

from __future__ import annotations

from pr_auto_reviewer.application.dtos.primitive_json import JsonObject, JsonValue
from pr_auto_reviewer.application.dtos.review_finding_payload_codec import (
    ReviewFindingPayloadCodec,
)
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.review_finding_rejection import (
    ReviewFindingRejection,
)
from pr_auto_reviewer.domain.value_objects.review_finding_rejection_kind import (
    ReviewFindingRejectionKind,
)


class PhaseResultPayloadCodec:
    """Serialize and restore phase metadata around primitive item payloads."""

    @classmethod
    def to_payload(cls, result: PhaseResult) -> JsonObject:
        """Return one phase result as primitive JSON-shaped data."""
        return {
            "items": [ReviewFindingPayloadCodec.to_payload(item) for item in result.items],
            "llm_verdict": result.llm_verdict,
            "llm_reason": result.llm_reason,
            "llm_summary": result.llm_summary,
            "llm_suggestions": [dict(entry) for entry in result.llm_suggestions],
            "llm_praise": [dict(entry) for entry in result.llm_praise],
            "turn_count": result.turn_count,
            "read_file_calls": result.read_file_calls,
            "read_file_paths": list(result.read_file_paths),
            "run_snippet_calls": result.run_snippet_calls,
            "unread_changed_files": list(result.unread_changed_files),
            "skip_reasons": list(result.skip_reasons),
            "rejections": [
                {
                    "raw_item_id": rejection.raw_item_id,
                    "kind": rejection.kind.value,
                    "message": rejection.message,
                }
                for rejection in result.rejections
            ],
            "coverage_gaps": list(result.coverage_gaps),
            "conversation_messages": [
                {"role": message.role, "content": message.content}
                for message in result.conversation_messages
            ],
        }

    @classmethod
    def from_payload(cls, payload: JsonObject | None) -> PhaseResult | None:
        """Restore optional phase metadata from primitive JSON-shaped data."""
        if payload is None:
            return None
        return PhaseResult(
            items=[
                ReviewFindingPayloadCodec.from_payload(entry)
                for entry in cls._objects(payload.get("items"))
            ],
            llm_verdict=cls._optional_text(payload.get("llm_verdict")),
            llm_reason=cls._text(payload.get("llm_reason")),
            llm_summary=cls._text(payload.get("llm_summary")),
            llm_suggestions=cls._text_objects(payload.get("llm_suggestions")),
            llm_praise=cls._text_objects(payload.get("llm_praise")),
            turn_count=cls._integer(payload.get("turn_count")),
            read_file_calls=cls._integer(payload.get("read_file_calls")),
            read_file_paths=tuple(cls._texts(payload.get("read_file_paths"))),
            run_snippet_calls=cls._integer(payload.get("run_snippet_calls")),
            unread_changed_files=tuple(
                cls._texts(payload.get("unread_changed_files"))
            ),
            skip_reasons=cls._texts(payload.get("skip_reasons")),
            rejections=cls._rejections(payload.get("rejections")),
            coverage_gaps=tuple(cls._texts(payload.get("coverage_gaps"))),
            conversation_messages=tuple(
                ConversationMessage(
                    role=cls._text(entry.get("role")),
                    content=cls._text(entry.get("content")),
                )
                for entry in cls._objects(payload.get("conversation_messages"))
            ),
        )

    @classmethod
    def _rejections(cls, value: JsonValue) -> tuple[ReviewFindingRejection, ...]:
        return tuple(
            ReviewFindingRejection(
                raw_item_id=cls._text(entry.get("raw_item_id")),
                kind=ReviewFindingRejectionKind(cls._text(entry.get("kind"))),
                message=cls._text(entry.get("message")),
            )
            for entry in cls._objects(value)
            if cls._text(entry.get("kind")) in {
                kind.value for kind in ReviewFindingRejectionKind
            }
        )

    @classmethod
    def _objects(cls, value: JsonValue) -> list[JsonObject]:
        """Read a JSON object collection or return an empty collection."""
        if not isinstance(value, list):
            return []
        return [entry for entry in value if isinstance(entry, dict)]

    @classmethod
    def _text_objects(cls, value: JsonValue) -> list[dict[str, str]]:
        """Read string-valued JSON object collections."""
        return [
            {key: cls._text(item) for key, item in entry.items()}
            for entry in cls._objects(value)
        ]

    @classmethod
    def _text(cls, value: JsonValue) -> str:
        """Read one string metadata value."""
        return value if isinstance(value, str) else ""

    @classmethod
    def _optional_text(cls, value: JsonValue) -> str | None:
        """Read one optional string metadata value."""
        return value if isinstance(value, str) or value is None else ""

    @classmethod
    def _texts(cls, value: JsonValue) -> list[str]:
        """Read a string collection."""
        if not isinstance(value, list):
            return []
        return [cls._text(item) for item in value]

    @classmethod
    def _integer(cls, value: JsonValue) -> int:
        """Read an integer metadata value."""
        return value if isinstance(value, int) and not isinstance(value, bool) else 0
