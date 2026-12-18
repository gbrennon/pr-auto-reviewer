"""Safe JSON codec for resumable review checkpoints."""

from __future__ import annotations

import math
from dataclasses import fields, is_dataclass
from enum import Enum
from typing import Any, ClassVar

from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.value_objects.conversation_checkpoint import (
    ConversationCheckpoint,
)
from pr_auto_reviewer.domain.value_objects.conversation_guardrails import (
    ConversationGuardrails,
)
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.conversation_turn_state import (
    ConversationTurnState,
)
from pr_auto_reviewer.domain.value_objects.conversation_turn_state_machine import (
    ConversationTurnStateMachine,
)
from pr_auto_reviewer.domain.value_objects.issue_category import IssueCategory
from pr_auto_reviewer.domain.value_objects.item_severity import ItemSeverity
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.phase_sequence_checkpoint import (
    PhaseSequenceCheckpoint,
)
from pr_auto_reviewer.domain.value_objects.review_checkpoint import ReviewCheckpoint
from pr_auto_reviewer.domain.value_objects.review_finding_rejection import (
    ReviewFindingRejection,
)
from pr_auto_reviewer.domain.value_objects.review_finding_rejection_kind import (
    ReviewFindingRejectionKind,
)
from pr_auto_reviewer.domain.value_objects.review_finding_status import (
    ReviewFindingStatus,
)
from pr_auto_reviewer.domain.value_objects.tool_call import ToolCall
from pr_auto_reviewer.domain.value_objects.tool_result import ToolResult
from pr_auto_reviewer.domain.value_objects.turn_kind import TurnKind
from pr_auto_reviewer.domain.value_objects.turn_parse_result import TurnParseResult


class ReviewCheckpointCodec:
    """Encode and decode only the approved checkpoint value-object graph."""

    SCHEMA_VERSION = 1
    _DATACLASSES: ClassVar[dict[str, type[Any]]] = {
        cls.__name__: cls
        for cls in (
            ConversationCheckpoint,
            ConversationGuardrails,
            ConversationMessage,
            ConversationTurnStateMachine,
            PhaseResult,
            PhaseSequenceCheckpoint,
            ReviewCheckpoint,
            ReviewFinding,
            ReviewFindingRejection,
            ToolCall,
            ToolResult,
            TurnParseResult,
        )
    }
    _ENUMS: ClassVar[dict[str, type[Enum]]] = {
        cls.__name__: cls
        for cls in (
            ConversationTurnState,
            ItemSeverity,
            IssueCategory,
            ReviewFindingRejectionKind,
            ReviewFindingStatus,
            TurnKind,
        )
    }
    _SENSITIVE_PARTS: ClassVar[tuple[str, ...]] = (
        "access_key",
        "api_key",
        "authorization",
        "credential",
        "password",
        "private_key",
        "prompt",
        "secret",
        "token",
    )
    _MAX_DIAGNOSTIC_VALUE_LENGTH: ClassVar[int] = 100

    @classmethod
    def encode(cls, checkpoint: ReviewCheckpoint) -> dict[str, Any]:
        """Return a JSON-shaped checkpoint or reject unsupported data."""
        if not isinstance(checkpoint, ReviewCheckpoint):
            raise TypeError("checkpoint must be a ReviewCheckpoint")
        cls._validate_checkpoint(checkpoint)
        encoded = cls._encode(checkpoint)
        if not isinstance(encoded, dict):
            raise TypeError("checkpoint did not encode as an object")
        return encoded["fields"]

    @classmethod
    def decode(cls, value: object) -> ReviewCheckpoint | None:
        """Restore a checkpoint, returning ``None`` for unusable data."""
        try:
            if not isinstance(value, dict):
                return None
            decoded = cls._decode({"__type__": "ReviewCheckpoint", "fields": value})
            if not isinstance(decoded, ReviewCheckpoint):
                return None
            cls._validate_checkpoint(decoded)
            return decoded
        except KeyError, TypeError, ValueError, AttributeError:
            return None

    @classmethod
    def _encode(
        cls,
        value: Any,
        field_name: str = "",
        *,
        diagnostic: bool = False,
    ) -> Any:
        if cls._is_sensitive(field_name):
            raise ValueError(f"sensitive checkpoint field: {field_name}")
        if isinstance(value, Enum):
            return cls._encode_enum(value)
        if isinstance(value, str):
            return cls._truncate_diagnostic(value) if diagnostic else value
        if value is None or isinstance(value, (int, float, bool)):
            return value
        if is_dataclass(value):
            return cls._encode_dataclass(value)
        return cls._encode_container(value, diagnostic=diagnostic)

    @classmethod
    def _encode_enum(cls, value: Enum) -> dict[str, Any]:
        if type(value).__name__ not in cls._ENUMS:
            raise ValueError(f"unsupported checkpoint enum: {type(value).__name__}")
        return {
            "__enum__": type(value).__name__,
            "value": cls._encode(value.value),
        }

    @classmethod
    def _encode_container(cls, value: Any, *, diagnostic: bool = False) -> Any:
        if isinstance(value, tuple):
            return {
                "__tuple__": [
                    cls._encode(item, diagnostic=diagnostic) for item in value
                ]
            }
        if isinstance(value, list):
            return [cls._encode(item, diagnostic=diagnostic) for item in value]
        if isinstance(value, dict):
            return cls._encode_dict(value, diagnostic=diagnostic)
        raise ValueError(f"unsupported checkpoint value: {type(value).__name__}")

    @classmethod
    def _encode_dataclass(cls, value: Any) -> dict[str, Any]:
        type_name = type(value).__name__
        if type_name not in cls._DATACLASSES:
            raise ValueError(f"unsupported checkpoint type: {type_name}")
        if isinstance(value, ConversationMessage):
            return cls._encode_conversation_message(value)
        if isinstance(value, ToolCall):
            return cls._encode_tool_call(value)
        if isinstance(value, ToolResult):
            return cls._encode_tool_result(value)
        return {
            "__type__": type_name,
            "fields": {
                item.name: cls._encode(getattr(value, item.name), item.name)
                for item in fields(value)
            },
        }

    @classmethod
    def _encode_conversation_message(cls, value: ConversationMessage) -> dict[str, Any]:
        fields_data: dict[str, Any] = {
            "role": cls._encode(value.role, "role"),
            "content": cls._encode(value.content, "content"),
        }
        if value.tool_call is not None:
            fields_data["tool_call"] = cls._encode(value.tool_call)
        if value.tool_result is not None:
            fields_data["tool_result"] = cls._encode(value.tool_result)
        return {"__type__": "ConversationMessage", "fields": fields_data}

    @classmethod
    def _encode_tool_call(cls, value: ToolCall) -> dict[str, Any]:
        return {
            "__type__": "ToolCall",
            "fields": {
                "tool_name": cls._encode(value.tool_name, "tool_name"),
                "arguments": cls._encode(
                    value.arguments,
                    "arguments",
                    diagnostic=True,
                ),
            },
        }

    @classmethod
    def _encode_tool_result(cls, value: ToolResult) -> dict[str, Any]:
        return {
            "__type__": "ToolResult",
            "fields": {
                "status": cls._encode(value.status, "status"),
                "data": cls._encode(value.data, "data", diagnostic=True),
                "error": cls._encode(value.error, "error"),
            },
        }

    @classmethod
    def _encode_dict(
        cls,
        value: dict[Any, Any],
        *,
        diagnostic: bool = False,
    ) -> dict[str, Any]:
        pairs = []
        for key, item in value.items():
            if not isinstance(key, (str, int, float, bool)):
                raise TypeError("checkpoint dictionary key is not primitive")
            if isinstance(key, str) and cls._is_sensitive(key):
                continue
            pairs.append(
                [
                    cls._encode(key),
                    cls._encode(item, str(key), diagnostic=diagnostic),
                ]
            )
        return {"__dict__": pairs}

    @classmethod
    def _decode(cls, value: Any) -> Any:
        if value is None or isinstance(value, (str, int, float, bool)):
            return value
        if isinstance(value, list):
            return [cls._decode(item) for item in value]
        if not isinstance(value, dict):
            raise TypeError("checkpoint JSON value is not supported")
        return cls._decode_object(value)

    @classmethod
    def _decode_object(cls, value: dict[str, Any]) -> Any:
        if "__tuple__" in value:
            return cls._decode_tuple(value["__tuple__"])
        if "__dict__" in value:
            return cls._decode_dict(value["__dict__"])
        if "__enum__" in value:
            return cls._decode_enum(value)
        if "__type__" in value:
            return cls._decode_dataclass(value)
        raise ValueError("untyped checkpoint object")

    @classmethod
    def _decode_tuple(cls, value: Any) -> tuple[Any, ...]:
        if not isinstance(value, list):
            raise TypeError("checkpoint tuple payload is malformed")
        return tuple(cls._decode(item) for item in value)

    @classmethod
    def _decode_dict(cls, value: Any) -> dict[Any, Any]:
        if not isinstance(value, list):
            raise TypeError("checkpoint dictionary payload is malformed")
        result: dict[Any, Any] = {}
        for pair in value:
            if not isinstance(pair, list) or len(pair) != 2:
                raise TypeError("checkpoint dictionary pair is malformed")
            key = cls._decode(pair[0])
            if isinstance(key, str) and cls._is_sensitive(key):
                raise ValueError("sensitive checkpoint dictionary key")
            result[key] = cls._decode(pair[1])
        return result

    @classmethod
    def _decode_enum(cls, value: dict[str, Any]) -> Enum:
        name = value.get("__enum__")
        if not isinstance(name, str):
            raise TypeError("unknown checkpoint enum")
        enum_type = cls._ENUMS.get(name)
        if enum_type is None or "value" not in value:
            raise TypeError("unknown checkpoint enum")
        return enum_type(cls._decode(value["value"]))

    @classmethod
    def _decode_dataclass(cls, value: dict[str, Any]) -> Any:
        name = value.get("__type__")
        if not isinstance(name, str):
            raise TypeError("unknown checkpoint object")
        data = value.get("fields")
        data_type = cls._DATACLASSES.get(name)
        if data_type is None or not isinstance(data, dict):
            raise TypeError("unknown checkpoint object")
        if any(cls._is_sensitive(key) for key in data):
            raise ValueError("sensitive checkpoint field")
        cls._require_tagged_enum_fields(data_type, data)
        if data_type is ConversationMessage:
            decoded = cls._decode_conversation_message(data)
        elif data_type is ToolCall:
            decoded = cls._decode_tool_call(data)
        elif data_type is ToolResult:
            decoded = cls._decode_tool_result(data)
        else:
            kwargs = {key: cls._decode(item) for key, item in data.items()}
            decoded = data_type(**kwargs)
        cls._validate_nested(decoded)
        return decoded

    @classmethod
    def _require_tagged_enum_fields(
        cls, data_type: type[Any], data: dict[str, Any]
    ) -> None:
        required = {
            ReviewFinding: ("severity", "category"),
            ConversationTurnStateMachine: ("current",),
            TurnParseResult: ("kind",),
        }
        optional = {ReviewFinding: ("status",)}
        for field_name in required.get(data_type, ()):
            field = data.get(field_name)
            if not isinstance(field, dict) or "__enum__" not in field:
                raise TypeError(f"checkpoint enum field {field_name} is invalid")
        for field_name in optional.get(data_type, ()):
            if field_name in data:
                field = data[field_name]
                if not isinstance(field, dict) or "__enum__" not in field:
                    raise TypeError(f"checkpoint enum field {field_name} is invalid")

    @classmethod
    def _validate_nested(cls, value: Any) -> None:
        if isinstance(value, ConversationMessage):
            if not isinstance(value.role, str) or not isinstance(value.content, str):
                raise TypeError("checkpoint message text is invalid")
            if value.tool_call is not None and not isinstance(
                value.tool_call, ToolCall
            ):
                raise TypeError("checkpoint message tool call is invalid")
            if value.tool_result is not None and not isinstance(
                value.tool_result, ToolResult
            ):
                raise TypeError("checkpoint message tool result is invalid")
            if value.tool_call is not None:
                cls._validate_nested(value.tool_call)
            if value.tool_result is not None:
                cls._validate_nested(value.tool_result)
            return

        if isinstance(value, ToolCall):
            if not isinstance(value.tool_name, str):
                raise TypeError("checkpoint tool name is invalid")
            cls._validate_payload_dict(value.arguments, "arguments")
            return

        if isinstance(value, ToolResult):
            if not isinstance(value.status, str):
                raise TypeError("checkpoint tool status is invalid")
            cls._validate_payload_dict(value.data, "data", allow_none=True)
            if value.error is not None and not isinstance(value.error, str):
                raise TypeError("checkpoint tool error is invalid")
            return

        if isinstance(value, TurnParseResult):
            if not isinstance(value.kind, TurnKind):
                raise TypeError("checkpoint turn kind is invalid")
            if value.tool_call is not None and not isinstance(
                value.tool_call, ToolCall
            ):
                raise TypeError("checkpoint parsed tool call is invalid")
            if value.phase_result is not None and not isinstance(
                value.phase_result, PhaseResult
            ):
                raise TypeError("checkpoint parsed phase result is invalid")
            if value.raw_items is not None:
                if not isinstance(value.raw_items, list) or any(
                    not isinstance(item, dict) for item in value.raw_items
                ):
                    raise TypeError("checkpoint parsed raw items are invalid")
                for item in value.raw_items:
                    cls._validate_safe_payload(item, "parsed raw items")
            if value.metadata is not None:
                cls._validate_safe_payload(value.metadata, "parsed metadata")
            if value.tool_call is not None:
                cls._validate_nested(value.tool_call)
            if value.phase_result is not None:
                cls._validate_nested(value.phase_result)
            return

        if isinstance(value, ConversationTurnStateMachine):
            if not isinstance(value.current, ConversationTurnState):
                raise TypeError("checkpoint turn state is invalid")
            if not cls._is_nonnegative_int(value.completed_tool_cycles):
                raise TypeError("checkpoint tool cycle count is invalid")
            return

        if isinstance(value, ConversationCheckpoint):
            cls._require_message_tuple(value.messages)
            cls._require_counter_pairs(value.guardrail_counters)
            cls._require_string_tuple(value.seen_tool_keys)
            cls._require_string_tuple(value.replayed_tool_keys)
            for field_name in (
                "consecutive_blocks",
                "run_snippet_count",
                "repeated_tool_call_streak",
            ):
                if not cls._is_nonnegative_int(getattr(value, field_name)):
                    raise TypeError(f"checkpoint loop {field_name} is invalid")
            for field_name in (
                "verdict_nudged",
                "coverage_autofill_attempted",
            ):
                if not isinstance(getattr(value, field_name), bool):
                    raise TypeError(f"checkpoint loop {field_name} is invalid")
            if value.last_verdict is not None and not isinstance(
                value.last_verdict, TurnParseResult
            ):
                raise TypeError("checkpoint last verdict is invalid")
            if value.current_turn_state is not None and not isinstance(
                value.current_turn_state, ConversationTurnStateMachine
            ):
                raise TypeError("checkpoint current turn state is invalid")
            for message in value.messages:
                cls._validate_nested(message)
            if value.current_turn_state is not None:
                cls._validate_nested(value.current_turn_state)
            if value.last_verdict is not None:
                cls._validate_nested(value.last_verdict)
            return

        if isinstance(value, ConversationGuardrails):
            for field_name in (
                "min_turns",
                "max_turns",
                "max_empty_responses",
                "max_unparseable_responses",
                "max_tool_calls",
                "max_demands",
                "demands_issued",
                "turn",
                "consecutive_empty",
                "consecutive_unparseable",
                "tool_calls",
            ):
                if not cls._is_nonnegative_int(getattr(value, field_name)):
                    raise TypeError(f"checkpoint guardrail {field_name} is invalid")
            if not isinstance(value.exploration_required, bool):
                raise TypeError("checkpoint guardrail flag is invalid")
            return

        if isinstance(value, ReviewFinding):
            if not isinstance(value.severity, ItemSeverity):
                raise TypeError("checkpoint finding severity is invalid")
            if not isinstance(value.category, IssueCategory):
                raise TypeError("checkpoint finding category is invalid")
            if value.file_path is not None and not isinstance(value.file_path, str):
                raise TypeError("checkpoint finding path is invalid")
            for field_name in (
                "description",
                "line",
                "id",
                "current_code",
                "suggested_fix",
                "root_cause",
                "reproduction",
                "acceptance_criteria",
                "detection_method",
                "status_explanation",
            ):
                if not isinstance(getattr(value, field_name), str):
                    raise TypeError(f"checkpoint finding {field_name} is invalid")
            if not isinstance(value.status, ReviewFindingStatus):
                raise TypeError("checkpoint finding status is invalid")
            return

        if isinstance(value, ReviewFindingRejection):
            if not isinstance(value.raw_item_id, str):
                raise TypeError("checkpoint rejection id is invalid")
            if not isinstance(value.kind, ReviewFindingRejectionKind):
                raise TypeError("checkpoint rejection kind is invalid")
            if not isinstance(value.message, str):
                raise TypeError("checkpoint rejection message is invalid")
            return

        if isinstance(value, PhaseResult):
            if not isinstance(value.items, list) or any(
                not isinstance(item, ReviewFinding) for item in value.items
            ):
                raise TypeError("checkpoint phase findings are invalid")
            if value.llm_verdict is not None and not isinstance(value.llm_verdict, str):
                raise TypeError("checkpoint phase verdict is invalid")
            for field_name in ("llm_reason", "llm_summary"):
                if not isinstance(getattr(value, field_name), str):
                    raise TypeError(f"checkpoint phase {field_name} is invalid")
            cls._require_string_dict_list(value.llm_suggestions, "suggestions")
            cls._require_string_dict_list(value.llm_praise, "praise")
            for field_name in (
                "turn_count",
                "read_file_calls",
                "run_snippet_calls",
            ):
                if not cls._is_nonnegative_int(getattr(value, field_name)):
                    raise TypeError(f"checkpoint phase {field_name} is invalid")
            cls._require_string_tuple(value.read_file_paths)
            cls._require_string_tuple(value.tool_actions)
            cls._require_string_tuple(value.unread_changed_files)
            cls._require_string_list(value.skip_reasons)
            if not isinstance(value.rejections, tuple) or any(
                not isinstance(item, ReviewFindingRejection)
                for item in value.rejections
            ):
                raise TypeError("checkpoint phase rejections are invalid")
            cls._require_string_tuple(value.coverage_gaps)
            cls._require_message_tuple(value.conversation_messages)
            for item in value.items:
                cls._validate_nested(item)
            for item in value.rejections:
                cls._validate_nested(item)
            for item in value.conversation_messages:
                cls._validate_nested(item)
            return

        if isinstance(value, PhaseSequenceCheckpoint):
            if not isinstance(value.phase_name, str):
                raise TypeError("checkpoint phase name is invalid")
            if not cls._is_nonnegative_int(
                value.phase_index
            ) or not cls._is_nonnegative_int(value.completed_turn):
                raise TypeError("checkpoint phase progress is invalid")
            if not isinstance(value.completed_phase_results, tuple) or any(
                not isinstance(item, PhaseResult)
                for item in value.completed_phase_results
            ):
                raise TypeError("checkpoint phase results are invalid")
            if not isinstance(value.completed_findings, tuple) or any(
                not isinstance(item, ReviewFinding) for item in value.completed_findings
            ):
                raise TypeError("checkpoint phase findings are invalid")
            if value.next_phase_brief is not None and not isinstance(
                value.next_phase_brief, str
            ):
                raise TypeError("checkpoint phase brief is invalid")
            cls._validate_accumulated(value.accumulated_praise, "praise")
            cls._validate_accumulated(value.accumulated_suggestions, "suggestions")
            for result in value.completed_phase_results:
                cls._validate_nested(result)
            for finding in value.completed_findings:
                cls._validate_nested(finding)
            return

        if isinstance(value, ReviewCheckpoint):
            cls._validate_checkpoint_fields(value)
            return

    @classmethod
    def _require_message_tuple(cls, value: Any) -> None:
        if not isinstance(value, tuple) or any(
            not isinstance(item, ConversationMessage) for item in value
        ):
            raise TypeError("checkpoint conversation messages are invalid")

    @classmethod
    def _require_counter_pairs(cls, value: Any) -> None:
        if not isinstance(value, tuple) or any(
            not isinstance(item, tuple)
            or len(item) != 2
            or not isinstance(item[0], str)
            or not cls._is_nonnegative_int(item[1])
            for item in value
        ):
            raise TypeError("checkpoint guardrail counters are invalid")

    @classmethod
    def _require_string_tuple(cls, value: Any) -> None:
        if not isinstance(value, tuple) or any(
            not isinstance(item, str) for item in value
        ):
            raise TypeError("checkpoint string tuple is invalid")

    @classmethod
    def _require_string_list(cls, value: Any) -> None:
        if not isinstance(value, list) or any(
            not isinstance(item, str) for item in value
        ):
            raise TypeError("checkpoint string list is invalid")

    @classmethod
    def _require_string_dict_list(cls, value: Any, field_name: str) -> None:
        if not isinstance(value, list) or any(
            not isinstance(item, dict)
            or any(
                not isinstance(key, str) or not isinstance(item_value, str)
                for key, item_value in item.items()
            )
            for item in value
        ):
            raise TypeError(f"checkpoint phase {field_name} is invalid")

    @classmethod
    def _validate_accumulated(cls, value: Any, field_name: str) -> None:
        if not isinstance(value, tuple):
            raise TypeError(f"checkpoint accumulated {field_name} is invalid")
        for item in value:
            cls._validate_safe_payload(item, f"accumulated {field_name}")

    @classmethod
    def _validate_safe_payload(cls, value: Any, field_name: str) -> None:
        if value is None or isinstance(value, (str, int, float, bool)):
            return
        if isinstance(value, (list, tuple)):
            for item in value:
                cls._validate_safe_payload(item, field_name)
            return
        if isinstance(value, dict):
            for key, item in value.items():
                if not isinstance(key, str):
                    raise TypeError(f"checkpoint {field_name} key is invalid")
                cls._validate_safe_payload(item, field_name)
            return
        raise TypeError(f"checkpoint {field_name} payload is invalid")

    @classmethod
    def _decode_conversation_message(cls, data: dict[str, Any]) -> ConversationMessage:
        if "role" not in data:
            raise TypeError("checkpoint message role is missing")
        role = cls._decode(data["role"])
        if "content" not in data:
            raise TypeError("checkpoint message content is missing")
        content = cls._decode(data["content"])
        if not isinstance(role, str):
            raise TypeError("checkpoint message role is invalid")
        if not isinstance(content, str):
            raise TypeError("checkpoint message content is invalid")
        tool_call = cls._decode(data["tool_call"]) if "tool_call" in data else None
        tool_result = (
            cls._decode(data["tool_result"]) if "tool_result" in data else None
        )
        return ConversationMessage(
            role=role,
            content=content,
            tool_call=tool_call,
            tool_result=tool_result,
        )

    @classmethod
    def _decode_tool_call(cls, data: dict[str, Any]) -> ToolCall:
        if "tool_name" not in data:
            raise TypeError("checkpoint tool name is missing")
        tool_name = cls._decode(data["tool_name"])
        if "arguments" not in data:
            raise TypeError("checkpoint tool arguments are missing")
        arguments = cls._decode(data["arguments"])
        if not isinstance(tool_name, str):
            raise TypeError("checkpoint tool name is invalid")
        cls._validate_payload_dict(arguments, "arguments")
        return ToolCall(
            tool_name=tool_name,
            arguments=cls._sanitize_payload(arguments),
        )

    @classmethod
    def _decode_tool_result(cls, data: dict[str, Any]) -> ToolResult:
        if "status" not in data:
            raise TypeError("checkpoint tool status is missing")
        status = cls._decode(data["status"])
        tool_data = cls._decode(data["data"]) if "data" in data else None
        error = cls._decode(data["error"]) if "error" in data else None
        if not isinstance(status, str):
            raise TypeError("checkpoint tool status is invalid")
        cls._validate_payload_dict(tool_data, "data", allow_none=True)
        if error is not None and not isinstance(error, str):
            raise TypeError("checkpoint tool error is invalid")
        return ToolResult(
            status=status,
            data=(cls._sanitize_payload(tool_data) if tool_data is not None else None),
            error=error,
        )

    @classmethod
    def _sanitize_payload(cls, value: Any) -> Any:
        if isinstance(value, str):
            return cls._truncate_diagnostic(value)
        if isinstance(value, list):
            return [cls._sanitize_payload(item) for item in value]
        if isinstance(value, tuple):
            return tuple(cls._sanitize_payload(item) for item in value)
        if isinstance(value, dict):
            return {
                key: cls._sanitize_payload(item)
                for key, item in value.items()
                if not isinstance(key, str) or not cls._is_sensitive(key)
            }
        return value

    @classmethod
    def _truncate_diagnostic(cls, value: str) -> str:
        if len(value) <= cls._MAX_DIAGNOSTIC_VALUE_LENGTH:
            return value
        return value[: cls._MAX_DIAGNOSTIC_VALUE_LENGTH - 3] + "..."

    @classmethod
    def _validate_payload_dict(
        cls,
        value: Any,
        field_name: str,
        *,
        allow_none: bool = False,
    ) -> None:
        if allow_none and value is None:
            return
        if not isinstance(value, dict):
            raise TypeError(f"checkpoint tool {field_name} is invalid")
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError(f"checkpoint tool {field_name} key is invalid")
            cls._validate_safe_payload(item, f"tool {field_name}")

    @classmethod
    def _validate_checkpoint(cls, checkpoint: ReviewCheckpoint) -> None:
        cls._validate_checkpoint_fields(checkpoint)

    @classmethod
    def _validate_checkpoint_fields(cls, checkpoint: ReviewCheckpoint) -> None:
        integer_fields = (
            "schema_version",
            "pr_number",
            "current_attempt",
            "feedback_round",
            "phase_index",
            "completed_turn",
            "next_resume_cycle",
        )
        for field_name in integer_fields:
            if not cls._is_nonnegative_int(getattr(checkpoint, field_name)):
                raise ValueError(f"checkpoint {field_name} is invalid")
        if checkpoint.schema_version != cls.SCHEMA_VERSION:
            raise ValueError("unknown checkpoint schema")
        if (
            not isinstance(checkpoint.active_elapsed_seconds, (int, float))
            or isinstance(checkpoint.active_elapsed_seconds, bool)
            or not math.isfinite(checkpoint.active_elapsed_seconds)
            or checkpoint.active_elapsed_seconds < 0
        ):
            raise TypeError("checkpoint elapsed duration is invalid")
        string_fields = (
            "repository",
            "head_sha",
            "review_session",
            "review_start_time",
            "phase_name",
            "checkpoint_id",
        )
        for field_name in string_fields:
            if not isinstance(getattr(checkpoint, field_name), str):
                raise TypeError(f"checkpoint {field_name} is invalid")
        if checkpoint.next_phase_brief is not None and not isinstance(
            checkpoint.next_phase_brief, str
        ):
            raise ValueError("checkpoint phase brief is invalid")
        if checkpoint.pending_terminal_result is not None and not isinstance(
            checkpoint.pending_terminal_result, PhaseResult
        ):
            raise ValueError("checkpoint terminal result is invalid")
        cls._validate_identity(checkpoint)
        if checkpoint.claimed_by_pid is not None and not cls._is_nonnegative_int(
            checkpoint.claimed_by_pid
        ):
            raise ValueError("checkpoint owner PID is invalid")
        cls._require_message_tuple(checkpoint.conversation_messages)
        cls._require_counter_pairs(checkpoint.guardrail_counters)
        cls._require_string_tuple(checkpoint.seen_tool_keys)
        cls._require_string_tuple(checkpoint.replayed_tool_keys)
        cls._validate_accumulated(checkpoint.accumulated_praise, "praise")
        cls._validate_accumulated(checkpoint.accumulated_suggestions, "suggestions")
        if checkpoint.current_turn_state is not None and not isinstance(
            checkpoint.current_turn_state, ConversationCheckpoint
        ):
            raise TypeError("checkpoint current turn state is invalid")
        if not isinstance(checkpoint.completed_phase_results, tuple) or any(
            not isinstance(item, PhaseSequenceCheckpoint)
            for item in checkpoint.completed_phase_results
        ):
            raise TypeError("checkpoint phase checkpoints are invalid")
        if not isinstance(checkpoint.completed_findings, tuple) or any(
            not isinstance(item, ReviewFinding)
            for item in checkpoint.completed_findings
        ):
            raise TypeError("checkpoint findings are invalid")
        if checkpoint.pending_terminal_result is not None:
            cls._validate_nested(checkpoint.pending_terminal_result)
        for message in checkpoint.conversation_messages:
            cls._validate_nested(message)
        for phase in checkpoint.completed_phase_results:
            cls._validate_nested(phase)
        for finding in checkpoint.completed_findings:
            cls._validate_nested(finding)
        if checkpoint.current_turn_state is not None:
            cls._validate_nested(checkpoint.current_turn_state)

    @classmethod
    def _validate_identity(cls, checkpoint: ReviewCheckpoint) -> None:
        if not isinstance(checkpoint.repository, str) or not checkpoint.repository:
            raise ValueError("checkpoint repository is missing")
        if not isinstance(checkpoint.head_sha, str) or not checkpoint.head_sha:
            raise ValueError("checkpoint head SHA is missing")
        if not cls._is_int(checkpoint.pr_number) or checkpoint.pr_number <= 0:
            raise ValueError("checkpoint PR number is invalid")

    @staticmethod
    def _is_int(value: object) -> bool:
        return isinstance(value, int) and not isinstance(value, bool)

    @staticmethod
    def _is_nonnegative_int(value: object) -> bool:
        if not isinstance(value, int) or isinstance(value, bool):
            return False
        return value >= 0

    @classmethod
    def _is_sensitive(cls, name: str) -> bool:
        lowered = name.lower()
        return any(part in lowered for part in cls._SENSITIVE_PARTS)
