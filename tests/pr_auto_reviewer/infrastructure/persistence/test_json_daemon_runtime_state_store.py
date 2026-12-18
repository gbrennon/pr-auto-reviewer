from __future__ import annotations

import json
import os
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest

from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.value_objects.active_review_progress import (
    ActiveReviewProgress,
)
from pr_auto_reviewer.domain.value_objects.conversation_checkpoint import (
    ConversationCheckpoint,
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
from pr_auto_reviewer.domain.value_objects.daemon_runtime_status import (
    DaemonRuntimeStatus,
)
from pr_auto_reviewer.domain.value_objects.daemon_state import DaemonState
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.phase_sequence_checkpoint import (
    PhaseSequenceCheckpoint,
)
from pr_auto_reviewer.domain.value_objects.review_checkpoint import ReviewCheckpoint
from pr_auto_reviewer.domain.value_objects.tool_call import ToolCall
from pr_auto_reviewer.domain.value_objects.tool_result import ToolResult
from pr_auto_reviewer.domain.value_objects.turn_kind import TurnKind
from pr_auto_reviewer.domain.value_objects.turn_parse_result import TurnParseResult
from pr_auto_reviewer.infrastructure.persistence.json_daemon_runtime_state_store import (
    JsonDaemonRuntimeStateStore,
)
from pr_auto_reviewer.infrastructure.persistence.review_checkpoint_codec import (
    ReviewCheckpointCodec,
)


class TestJsonDaemonRuntimeStateStore:
    """Verifies atomic recording and deserialization of daemon runtime state."""

    @staticmethod
    def _fail_replace(_source: object, _destination: object) -> None:
        raise OSError("disk full")

    def _checkpoint(
        self,
        *,
        head_sha: str = "abc123",
        claimed_by_pid: int | None = None,
    ) -> ReviewCheckpoint:
        finding = ReviewFinding(
            severity="major",
            category="bug",
            file_path="src/app.py",
            description="A real finding",
            id="item-1",
        )
        message = ConversationMessage(
            role="assistant",
            content="I inspected the file.",
            tool_call=ToolCall(
                tool_name="read_file",
                arguments={"path": "src/app.py"},
            ),
        )
        conversation = ConversationCheckpoint(
            messages=(message,),
            guardrail_counters=(("empty", 0), ("unparseable", 1)),
            seen_tool_keys=("read_file:src/app.py",),
            replayed_tool_keys=(),
            current_turn_state=ConversationTurnStateMachine(
                current=ConversationTurnState.RESULT_DELIVERED,
                completed_tool_cycles=1,
            ),
        )
        phase = PhaseSequenceCheckpoint(
            phase_name="bug_hunt",
            phase_index=1,
            completed_turn=3,
            completed_phase_results=(
                PhaseResult(
                    items=[finding],
                    llm_verdict="changes_requested",
                    llm_reason="A finding was verified.",
                    llm_summary="One finding.",
                    llm_suggestions=[{"text": "Add a test."}],
                    llm_praise=[{"text": "Good evidence."}],
                    turn_count=3,
                    read_file_calls=1,
                    read_file_paths=("src/app.py",),
                    run_snippet_calls=1,
                    tool_actions=("read_file",),
                    unread_changed_files=(),
                    skip_reasons=[],
                    rejections=(),
                    coverage_gaps=(),
                    conversation_messages=(message,),
                ),
            ),
            completed_findings=(finding,),
            next_phase_brief="Continue.",
            accumulated_praise=(),
            accumulated_suggestions=("Consider a test.",),
        )
        return ReviewCheckpoint(
            schema_version=1,
            repository="owner/repo",
            pr_number=42,
            head_sha=head_sha,
            review_session="session-1",
            review_start_time="2026-12-16T00:00:00+00:00",
            active_elapsed_seconds=20.5,
            current_attempt=1,
            feedback_round=2,
            phase_name="bug_hunt",
            phase_index=1,
            completed_turn=4,
            conversation_messages=(message,),
            guardrail_counters=(("empty", 0), ("unparseable", 1)),
            seen_tool_keys=("read_file:src/app.py",),
            replayed_tool_keys=(),
            accumulated_praise=("Good evidence.",),
            accumulated_suggestions=("Consider a test.",),
            current_turn_state=conversation,
            completed_phase_results=(phase,),
            completed_findings=(finding,),
            next_phase_brief="Continue.",
            next_resume_cycle=5,
            claimed_by_pid=claimed_by_pid,
        )

    @staticmethod
    def _redacted_checkpoint(checkpoint: ReviewCheckpoint) -> ReviewCheckpoint:
        message = checkpoint.conversation_messages[0]
        safe_message = ConversationMessage(
            role=message.role,
            content=message.content,
            tool_call=(
                ToolCall(
                    tool_name=message.tool_call.tool_name,
                    arguments={
                        key: value
                        for key, value in message.tool_call.arguments.items()
                        if key.lower()
                        not in {"credential", "password", "secret", "token"}
                    },
                )
                if message.tool_call is not None
                else None
            ),
            tool_result=(
                ToolResult(
                    status=message.tool_result.status,
                    data=(
                        {
                            key: value
                            for key, value in message.tool_result.data.items()
                            if key.lower()
                            not in {"credential", "password", "secret", "token"}
                        }
                        if message.tool_result.data is not None
                        else None
                    ),
                    error=message.tool_result.error,
                )
                if message.tool_result is not None
                else None
            ),
        )
        safe_conversation = (
            replace(
                checkpoint.current_turn_state,
                messages=(safe_message,),
            )
            if checkpoint.current_turn_state is not None
            else None
        )
        safe_phase_checkpoints = tuple(
            replace(
                phase_checkpoint,
                completed_phase_results=tuple(
                    replace(result, conversation_messages=(safe_message,))
                    for result in phase_checkpoint.completed_phase_results
                ),
            )
            for phase_checkpoint in checkpoint.completed_phase_results
        )
        return replace(
            checkpoint,
            conversation_messages=(safe_message,),
            current_turn_state=safe_conversation,
            completed_phase_results=safe_phase_checkpoints,
        )

    def test_decode_rejects_malformed_nested_phase_progress(self) -> None:
        encoded = ReviewCheckpointCodec.encode(self._checkpoint())
        phase_payload = encoded["completed_phase_results"]["__tuple__"][0]
        phase_payload["fields"]["phase_index"] = "invalid"

        assert ReviewCheckpointCodec.decode(encoded) is None

    def test_decode_rejects_missing_conversation_message_content(self) -> None:
        encoded = deepcopy(ReviewCheckpointCodec.encode(self._checkpoint()))
        message_fields = encoded["conversation_messages"]["__tuple__"][0]["fields"]
        message_fields.pop("content")

        assert ReviewCheckpointCodec.decode(encoded) is None

    def test_decode_rejects_missing_tool_call_arguments(self) -> None:
        encoded = deepcopy(ReviewCheckpointCodec.encode(self._checkpoint()))
        tool_fields = encoded["conversation_messages"]["__tuple__"][0]["fields"][
            "tool_call"
        ]["fields"]
        tool_fields.pop("arguments")

        assert ReviewCheckpointCodec.decode(encoded) is None

    @pytest.mark.parametrize(
        "raw_enum",
        (
            "major",
            {"value": "major"},
        ),
    )
    def test_decode_rejects_raw_enum_payloads(self, raw_enum: object) -> None:
        encoded = deepcopy(ReviewCheckpointCodec.encode(self._checkpoint()))
        finding_fields = encoded["completed_findings"]["__tuple__"][0]["fields"]
        finding_fields["severity"] = raw_enum

        assert ReviewCheckpointCodec.decode(encoded) is None

    @pytest.mark.parametrize(
        "elapsed_seconds",
        (-1.0, float("nan"), float("inf"), float("-inf")),
    )
    def test_decode_rejects_invalid_elapsed_seconds(
        self, elapsed_seconds: float
    ) -> None:
        encoded = deepcopy(ReviewCheckpointCodec.encode(self._checkpoint()))
        encoded["active_elapsed_seconds"] = elapsed_seconds

        assert ReviewCheckpointCodec.decode(encoded) is None

    def test_decode_rejects_malformed_last_verdict(self) -> None:
        checkpoint = self._checkpoint()
        assert checkpoint.current_turn_state is not None
        conversation = replace(
            checkpoint.current_turn_state,
            last_verdict=TurnParseResult(kind=TurnKind.VERDICT),
        )
        encoded = deepcopy(
            ReviewCheckpointCodec.encode(
                replace(checkpoint, current_turn_state=conversation)
            )
        )
        verdict_fields = encoded["current_turn_state"]["fields"]["last_verdict"][
            "fields"
        ]
        verdict_fields["kind"] = "verdict"

        assert ReviewCheckpointCodec.decode(encoded) is None

    def test_checkpoint_redacts_sensitive_and_truncates_oversized_tool_arguments(
        self,
        tmp_path: Path,
    ) -> None:
        oversized_value = "x" * 150
        sensitive_values = {
            "api_token": "RAW_API_TOKEN",
            "db_password": "RAW_DB_PASSWORD",
            "user_credential": "RAW_USER_CREDENTIAL",
        }
        message = ConversationMessage(
            role="assistant",
            content="safe context",
            tool_call=ToolCall(
                tool_name="read_file",
                arguments={
                    "path": oversized_value,
                    **sensitive_values,
                },
            ),
        )
        checkpoint = replace(self._checkpoint(), conversation_messages=(message,))
        state_path = tmp_path / "daemon-status.json"
        store = JsonDaemonRuntimeStateStore(state_path)

        store.save_checkpoint(checkpoint)

        raw_text = state_path.read_text(encoding="utf-8")
        assert oversized_value not in raw_text
        for sensitive_value in sensitive_values.values():
            assert sensitive_value not in raw_text
        loaded = store.read_checkpoint("owner/repo", 42)
        assert loaded is not None
        loaded_message = loaded.conversation_messages[0]
        assert loaded_message.tool_call is not None
        assert loaded_message.tool_call.arguments == {
            "path": oversized_value[:97] + "..."
        }
        assert "safe context" in raw_text

    @pytest.mark.parametrize(
        ("field", "invalid"),
        (
            ("schema_version", 2),
            ("repository", 42),
            ("repository", ""),
            ("head_sha", 42),
            ("head_sha", ""),
            ("pr_number", 0),
            ("pr_number", -1),
            ("pr_number", True),
            ("pr_number", "42"),
        ),
    )
    def test_decode_rejects_invalid_checkpoint_identity(
        self,
        field: str,
        invalid: object,
    ) -> None:
        encoded = deepcopy(ReviewCheckpointCodec.encode(self._checkpoint()))
        encoded[field] = invalid

        assert ReviewCheckpointCodec.decode(encoded) is None

    @pytest.mark.parametrize("field", ("repository", "head_sha", "pr_number"))
    def test_decode_rejects_missing_checkpoint_identity(
        self,
        field: str,
    ) -> None:
        encoded = deepcopy(ReviewCheckpointCodec.encode(self._checkpoint()))
        encoded.pop(field)

        assert ReviewCheckpointCodec.decode(encoded) is None

    def test_decode_rejects_unknown_nested_enum(self) -> None:
        encoded = deepcopy(ReviewCheckpointCodec.encode(self._checkpoint()))
        finding_payload = encoded["completed_findings"]["__tuple__"][0]
        finding_payload["fields"]["severity"] = {
            "__enum__": "ItemSeverity",
            "value": "unknown-severity",
        }

        assert ReviewCheckpointCodec.decode(encoded) is None

    @pytest.mark.parametrize(
        "mutate",
        (
            lambda encoded: encoded["conversation_messages"].update(
                {"__tuple__": {"not": "a-list"}}
            ),
            lambda encoded: encoded["conversation_messages"]["__tuple__"][0]["fields"][
                "tool_call"
            ]["fields"]["arguments"].update({"__dict__": [["malformed-pair"]]}),
        ),
    )
    def test_decode_rejects_malformed_nested_collection_shapes(
        self,
        mutate: object,
    ) -> None:
        encoded = deepcopy(ReviewCheckpointCodec.encode(self._checkpoint()))
        mutate(encoded)  # type: ignore[operator]

        assert ReviewCheckpointCodec.decode(encoded) is None

    @pytest.mark.parametrize(
        ("path", "invalid"),
        (
            (
                ("conversation_messages", "__tuple__", 0, "fields", "role"),
                42,
            ),
            (
                ("conversation_messages", "__tuple__", 0, "fields", "content"),
                {"__dict__": []},
            ),
            (
                ("conversation_messages", "__tuple__", 0, "fields", "tool_call"),
                "not-a-tool-call",
            ),
            (
                ("conversation_messages", "__tuple__", 0, "fields", "tool_result"),
                "not-a-tool-result",
            ),
            (
                (
                    "current_turn_state",
                    "fields",
                    "messages",
                    "__tuple__",
                    0,
                    "fields",
                    "content",
                ),
                42,
            ),
            (
                (
                    "current_turn_state",
                    "fields",
                    "current_turn_state",
                ),
                "not-a-state-machine",
            ),
            (
                (
                    "completed_phase_results",
                    "__tuple__",
                    0,
                    "fields",
                    "completed_phase_results",
                    "__tuple__",
                    0,
                    "fields",
                    "llm_reason",
                ),
                42,
            ),
            (
                (
                    "completed_phase_results",
                    "__tuple__",
                    0,
                    "fields",
                    "completed_findings",
                    "__tuple__",
                    0,
                    "fields",
                    "description",
                ),
                42,
            ),
            (
                (
                    "completed_findings",
                    "__tuple__",
                    0,
                    "fields",
                    "description",
                ),
                42,
            ),
            (
                ("accumulated_praise", "__tuple__", 0),
                {"__dict__": [[1, "invalid-key"]]},
            ),
            (
                ("accumulated_suggestions", "__tuple__", 0),
                {"__dict__": [[1, "invalid-key"]]},
            ),
            (
                (
                    "pending_terminal_result",
                    "fields",
                    "turn_count",
                ),
                "invalid-counter",
            ),
            (
                (
                    "guardrail_counters",
                    "__tuple__",
                    0,
                    "__tuple__",
                    1,
                ),
                True,
            ),
            (("next_resume_cycle",), False),
        ),
    )
    def test_decode_rejects_malformed_nested_checkpoint_shapes(
        self,
        path: tuple[str | int, ...],
        invalid: object,
    ) -> None:
        checkpoint = self._checkpoint()
        if path[0] == "pending_terminal_result":
            checkpoint = replace(checkpoint, pending_terminal_result=PhaseResult())
        encoded = deepcopy(ReviewCheckpointCodec.encode(checkpoint))
        payload: object = encoded
        for key in path[:-1]:
            payload = payload[key]  # type: ignore[index]
        payload[path[-1]] = invalid  # type: ignore[index]

        assert ReviewCheckpointCodec.decode(encoded) is None

    def test_checkpoint_json_preserves_context_and_omits_sensitive_payloads(
        self,
        tmp_path: Path,
    ) -> None:
        state_path = tmp_path / "daemon-status.json"
        store = JsonDaemonRuntimeStateStore(state_path)
        message = ConversationMessage(
            role="assistant",
            content="Previous assistant context",
            tool_call=ToolCall(
                tool_name="read_file",
                arguments={"path": "src/app.py", "token": "RAW_TOOL_SECRET"},
            ),
            tool_result=ToolResult(
                status="success",
                data={
                    "content": "safe result",
                    "secret": "RAW_RESULT_SECRET",
                },
                error="safe",
            ),
        )
        checkpoint = replace(
            self._checkpoint(),
            conversation_messages=(message,),
        )

        store.save_checkpoint(checkpoint)
        raw_text = state_path.read_text(encoding="utf-8")
        loaded = store.read_checkpoint("owner/repo", 42)
        assert loaded is not None

        assert "Previous assistant context" in raw_text
        assert "RAW_TOOL_SECRET" not in raw_text
        assert "RAW_RESULT_SECRET" not in raw_text
        loaded_message = loaded.conversation_messages[0]
        assert loaded_message.content == "Previous assistant context"
        assert loaded_message.tool_call is not None
        assert loaded_message.tool_call.arguments == {"path": "src/app.py"}
        assert loaded_message.tool_result is not None
        assert loaded_message.tool_result.data == {"content": "safe result"}
        loaded_phase = loaded.completed_phase_results[0].completed_phase_results[0]
        assert loaded_phase.tool_actions == ("read_file",)

    def test_checkpoint_json_redacts_sensitive_payloads_deeply(
        self,
        tmp_path: Path,
    ) -> None:
        sensitive_values = {
            "prompt": "RAW_PROMPT_VALUE",
            "credential": "RAW_CREDENTIAL_VALUE",
            "password": "RAW_PASSWORD_VALUE",
            "access_token": "RAW_ACCESS_TOKEN_VALUE",
            "secret": "RAW_SECRET_VALUE",
        }
        message = ConversationMessage(
            role="assistant",
            content="safe assistant context",
            tool_call=ToolCall(
                tool_name="read_file",
                arguments={"path": "src/app.py", **sensitive_values},
            ),
            tool_result=ToolResult(
                status="success",
                data={"content": "safe tool result", **sensitive_values},
            ),
        )
        base = self._checkpoint()
        assert base.current_turn_state is not None
        assert base.completed_phase_results
        phase_checkpoint = base.completed_phase_results[0]
        assert phase_checkpoint.completed_phase_results
        phase_result = phase_checkpoint.completed_phase_results[0]
        phase_result = replace(
            phase_result,
            llm_suggestions=[
                {"text": "safe suggestion", "prompt": sensitive_values["prompt"]}
            ],
            llm_praise=[
                {
                    "text": "safe praise",
                    "credential": sensitive_values["credential"],
                }
            ],
            conversation_messages=(message,),
        )
        checkpoint = replace(
            base,
            conversation_messages=(message,),
            current_turn_state=replace(
                base.current_turn_state,
                messages=(message,),
            ),
            completed_phase_results=(
                replace(
                    phase_checkpoint,
                    completed_phase_results=(phase_result,),
                ),
            ),
            accumulated_praise=(
                {"text": "safe praise", "password": sensitive_values["password"]},
            ),
            accumulated_suggestions=(
                {
                    "text": "safe suggestion",
                    "access_token": sensitive_values["access_token"],
                },
            ),
            pending_terminal_result=phase_result,
        )
        state_path = tmp_path / "daemon-status.json"
        store = JsonDaemonRuntimeStateStore(state_path)

        store.save_checkpoint(checkpoint)

        raw_text = state_path.read_text(encoding="utf-8")
        for sensitive_value in sensitive_values.values():
            assert sensitive_value not in raw_text
        assert "safe assistant context" in raw_text
        assert "safe tool result" in raw_text
        loaded = store.read_checkpoint("owner/repo", 42)
        assert loaded is not None
        assert loaded.current_turn_state is not None
        assert loaded.pending_terminal_result is not None
        messages = (
            loaded.conversation_messages,
            loaded.current_turn_state.messages,
            loaded.completed_phase_results[0]
            .completed_phase_results[0]
            .conversation_messages,
            loaded.pending_terminal_result.conversation_messages,
        )
        for nested_messages in messages:
            restored = nested_messages[0]
            assert restored.content == "safe assistant context"
            assert restored.tool_call is not None
            assert restored.tool_call.arguments == {"path": "src/app.py"}
            assert restored.tool_result is not None
            assert restored.tool_result.data == {"content": "safe tool result"}
        assert loaded.completed_phase_results[0].completed_phase_results[
            0
        ].llm_suggestions == [{"text": "safe suggestion"}]
        assert loaded.completed_phase_results[0].completed_phase_results[
            0
        ].llm_praise == [{"text": "safe praise"}]
        assert loaded.accumulated_praise == ({"text": "safe praise"},)
        assert loaded.accumulated_suggestions == ({"text": "safe suggestion"},)

    def test_checkpoint_round_trip_preserves_nested_values(
        self,
        tmp_path: Path,
    ) -> None:
        store = JsonDaemonRuntimeStateStore(tmp_path / "daemon-status.json")
        checkpoint = self._checkpoint()
        expected = self._redacted_checkpoint(checkpoint)

        store.save_checkpoint(checkpoint)

        assert store.read_checkpoint("owner/repo", 42) == expected
        assert store.list_checkpoints() == (expected,)

    def test_checkpoint_round_trip_preserves_pending_terminal_result(
        self,
        tmp_path: Path,
    ) -> None:
        base = self._checkpoint()
        assert base.completed_phase_results
        assert base.completed_phase_results[0].completed_phase_results
        phase_result = base.completed_phase_results[0].completed_phase_results[0]
        pending_message = ConversationMessage(
            role="tool",
            content="safe pending terminal context",
            tool_call=ToolCall(
                tool_name="read_file",
                arguments={"path": "src/pending.py", "line_start": 7},
            ),
            tool_result=ToolResult(
                status="success",
                data={"content": "return value", "line_count": 1},
            ),
        )
        pending_result = replace(
            phase_result,
            llm_verdict="approved",
            llm_reason="pending result reason",
            llm_summary="pending result summary",
            conversation_messages=(pending_message,),
        )
        checkpoint = replace(
            base,
            pending_terminal_result=pending_result,
        )
        store = JsonDaemonRuntimeStateStore(tmp_path / "daemon-status.json")

        store.save_checkpoint(checkpoint)

        loaded = store.read_checkpoint("owner/repo", 42)
        assert loaded == self._redacted_checkpoint(checkpoint)
        assert loaded is not None
        assert loaded.pending_terminal_result == pending_result
        assert loaded.current_turn_state == checkpoint.current_turn_state
        assert loaded.completed_phase_results == checkpoint.completed_phase_results
        assert loaded.completed_findings == checkpoint.completed_findings

    def test_checkpoint_round_trip_preserves_resumed_conversation_context(
        self,
        tmp_path: Path,
    ) -> None:
        store = JsonDaemonRuntimeStateStore(tmp_path / "daemon-status.json")
        message = ConversationMessage(
            role="assistant",
            content="The file contains a missing validation branch.",
            tool_call=ToolCall(
                tool_name="read_file",
                arguments={"path": "src/app.py", "line_start": 12},
            ),
            tool_result=ToolResult(
                status="success",
                data={"content": "if value:", "line_count": 1},
            ),
        )
        checkpoint = replace(
            self._checkpoint(),
            conversation_messages=(message,),
        )

        store.save_checkpoint(checkpoint)

        loaded = store.read_checkpoint("owner/repo", 42)
        assert loaded is not None
        restored = loaded.conversation_messages[0]
        assert restored == message
        assert restored.tool_call is not None
        assert restored.tool_call.arguments == {
            "path": "src/app.py",
            "line_start": 12,
        }
        assert restored.tool_result is not None
        assert restored.tool_result.data == {
            "content": "if value:",
            "line_count": 1,
        }

    def test_checkpoint_save_is_idempotent_for_identity(
        self,
        tmp_path: Path,
    ) -> None:
        store = JsonDaemonRuntimeStateStore(tmp_path / "daemon-status.json")
        first = self._checkpoint()
        second = self._checkpoint()
        second = ReviewCheckpoint(
            schema_version=second.schema_version,
            repository=second.repository,
            pr_number=second.pr_number,
            head_sha=second.head_sha,
            review_session=second.review_session,
            review_start_time=second.review_start_time,
            active_elapsed_seconds=30.0,
            current_attempt=second.current_attempt,
            feedback_round=second.feedback_round,
            phase_name=second.phase_name,
            phase_index=second.phase_index,
            completed_turn=second.completed_turn,
            conversation_messages=second.conversation_messages,
            guardrail_counters=second.guardrail_counters,
            seen_tool_keys=second.seen_tool_keys,
            replayed_tool_keys=second.replayed_tool_keys,
            accumulated_praise=second.accumulated_praise,
            accumulated_suggestions=second.accumulated_suggestions,
            current_turn_state=second.current_turn_state,
            completed_phase_results=second.completed_phase_results,
            completed_findings=second.completed_findings,
            next_phase_brief=second.next_phase_brief,
            next_resume_cycle=second.next_resume_cycle,
            checkpoint_id=second.checkpoint_id,
            claimed_by_pid=second.claimed_by_pid,
        )

        store.save_checkpoint(first)
        store.save_checkpoint(second)

        assert store.list_checkpoints() == (self._redacted_checkpoint(second),)

    def test_claim_removes_stale_head_checkpoint(
        self,
        tmp_path: Path,
    ) -> None:
        store = JsonDaemonRuntimeStateStore(tmp_path / "daemon-status.json")
        store.save_checkpoint(self._checkpoint(head_sha="old-sha"))

        result = store.claim_checkpoint("owner/repo", 42, "new-sha", os.getpid(), 6)

        assert result is None
        assert store.read_checkpoint("owner/repo", 42) is None
        assert store.list_checkpoints() == ()

    def test_claim_refuses_not_due_checkpoint(
        self,
        tmp_path: Path,
    ) -> None:
        store = JsonDaemonRuntimeStateStore(tmp_path / "daemon-status.json")
        store.save_checkpoint(self._checkpoint())

        result = store.claim_checkpoint("owner/repo", 42, "abc123", os.getpid(), 4)

        assert result is None
        assert store.read_checkpoint("owner/repo", 42) is not None

    def test_claim_allows_same_owner_to_resume_next_cycle(
        self,
        tmp_path: Path,
    ) -> None:
        store = JsonDaemonRuntimeStateStore(tmp_path / "daemon-status.json")
        store.save_checkpoint(self._checkpoint())

        claimed = store.claim_checkpoint("owner/repo", 42, "abc123", os.getpid(), 6)
        resumed = store.claim_checkpoint("owner/repo", 42, "abc123", os.getpid(), 7)

        assert claimed is not None
        assert claimed.claimed_by_pid == os.getpid()
        assert claimed.next_resume_cycle == 6
        assert resumed is not None
        assert resumed.claimed_by_pid == os.getpid()
        assert resumed.next_resume_cycle == 7

    def test_claim_accepts_exact_resume_cycle_boundary(
        self,
        tmp_path: Path,
    ) -> None:
        store = JsonDaemonRuntimeStateStore(tmp_path / "daemon-status.json")
        store.save_checkpoint(self._checkpoint())

        claimed = store.claim_checkpoint("owner/repo", 42, "abc123", os.getpid(), 5)

        assert claimed is not None
        assert claimed.next_resume_cycle == 5
        assert claimed.claimed_by_pid == os.getpid()

    def test_second_live_owner_cannot_change_first_claim(
        self,
        tmp_path: Path,
    ) -> None:
        store = JsonDaemonRuntimeStateStore(tmp_path / "daemon-status.json")
        store.save_checkpoint(self._checkpoint())
        first_owner = os.getpid()
        second_owner = os.getppid()

        claimed = store.claim_checkpoint(
            "owner/repo",
            42,
            "abc123",
            first_owner,
            5,
        )
        duplicate = store.claim_checkpoint(
            "owner/repo",
            42,
            "abc123",
            second_owner,
            6,
        )

        assert claimed is not None
        assert duplicate is None
        retained = store.read_checkpoint("owner/repo", 42)
        assert retained is not None
        assert retained.claimed_by_pid == first_owner
        assert retained.next_resume_cycle == 5

    def test_wrong_identity_clear_and_release_retain_checkpoint(
        self,
        tmp_path: Path,
    ) -> None:
        store = JsonDaemonRuntimeStateStore(tmp_path / "daemon-status.json")
        store.save_checkpoint(self._checkpoint())
        expected = self._redacted_checkpoint(self._checkpoint())

        store.clear_checkpoint("owner/repo", 42, "wrong-sha")
        assert store.read_checkpoint("owner/repo", 42) == expected

        claimed = store.claim_checkpoint("owner/repo", 42, "abc123", os.getpid(), 5)
        assert claimed is not None
        store.release_checkpoint("owner/repo", 42, "wrong-sha", os.getpid())
        store.release_checkpoint("owner/repo", 42, "abc123", os.getppid())

        retained = store.read_checkpoint("owner/repo", 42)
        assert retained is not None
        assert retained.claimed_by_pid == os.getpid()
        assert retained.next_resume_cycle == 5

    def test_claim_reclaims_checkpoint_owned_by_dead_pid(
        self,
        tmp_path: Path,
    ) -> None:
        store = JsonDaemonRuntimeStateStore(tmp_path / "daemon-status.json")
        store.save_checkpoint(self._checkpoint(claimed_by_pid=999_999_999))

        claimed = store.claim_checkpoint("owner/repo", 42, "abc123", os.getpid(), 8)

        assert claimed is not None
        assert claimed.claimed_by_pid == os.getpid()
        assert claimed.next_resume_cycle == 8

    def test_release_checkpoint_clears_only_matching_claim(
        self,
        tmp_path: Path,
    ) -> None:
        store = JsonDaemonRuntimeStateStore(tmp_path / "daemon-status.json")
        store.save_checkpoint(self._checkpoint())
        claimed = store.claim_checkpoint("owner/repo", 42, "abc123", os.getpid(), 5)

        assert claimed is not None

        store.release_checkpoint("owner/repo", 42, "abc123", os.getpid())

        released = store.read_checkpoint("owner/repo", 42)
        assert released is not None
        assert released.claimed_by_pid is None

    def test_release_checkpoint_does_not_clear_other_owner_claim(
        self,
        tmp_path: Path,
    ) -> None:
        store = JsonDaemonRuntimeStateStore(tmp_path / "daemon-status.json")
        store.save_checkpoint(self._checkpoint(claimed_by_pid=999_999_999))

        store.release_checkpoint("owner/repo", 42, "abc123", os.getpid())

        retained = store.read_checkpoint("owner/repo", 42)
        assert retained is not None
        assert retained.claimed_by_pid == 999_999_999

    def test_malformed_checkpoint_is_rejected_without_status_loss(
        self,
        tmp_path: Path,
    ) -> None:
        state_path = tmp_path / "daemon-status.json"
        status = DaemonRuntimeStatus(
            pid=12345,
            daemon_mode=True,
            state=DaemonState.IDLE,
            updated_at="2026-11-09T18:00:00Z",
            poll_interval_seconds=600,
            allowed_repositories=(),
            review_elapsed_seconds=42.5,
            review_threshold_seconds=1200,
            cycle_overrun=True,
            pause_reason="review_threshold_exceeded",
            checkpoint_phase_name="bug_hunt",
            checkpoint_phase_index=1,
            checkpoint_turn=4,
            resumable_checkpoint_count=2,
            next_resume_cycle=7,
        )
        store = JsonDaemonRuntimeStateStore(state_path)
        store.record_status(status)
        raw = json.loads(state_path.read_text(encoding="utf-8"))
        raw["review_checkpoints"] = [
            {
                "schema_version": 99,
                "repository": "owner/repo",
                "pr_number": 42,
                "head_sha": "abc123",
            }
        ]
        state_path.write_text(json.dumps(raw), encoding="utf-8")

        assert store.read_checkpoint("owner/repo", 42) is None
        assert store.list_checkpoints() == ()
        assert store.read_status() == status

    def test_old_status_only_file_has_no_checkpoint(
        self,
        tmp_path: Path,
    ) -> None:
        store = JsonDaemonRuntimeStateStore(tmp_path / "daemon-status.json")
        status = DaemonRuntimeStatus(
            pid=12345,
            daemon_mode=True,
            state=DaemonState.IDLE,
            updated_at="2026-11-09T18:00:00Z",
            poll_interval_seconds=600,
            allowed_repositories=(),
        )

        store.record_status(status)

        assert store.read_status() == status
        assert store.read_checkpoint("owner/repo", 42) is None
        assert store.list_checkpoints() == ()

    def test_read_returns_none_when_state_file_does_not_exist(
        self,
        tmp_path: Path,
    ) -> None:
        state_path = tmp_path / "daemon-status.json"
        store = JsonDaemonRuntimeStateStore(state_path)

        result = store.read_status()

        assert result is None

    def test_record_and_read_idle_status(self, tmp_path: Path) -> None:
        state_path = tmp_path / "daemon-status.json"
        store = JsonDaemonRuntimeStateStore(state_path)
        status = DaemonRuntimeStatus(
            pid=12345,
            daemon_mode=True,
            state=DaemonState.IDLE,
            updated_at="2026-11-09T18:00:00Z",
            poll_interval_seconds=600,
            allowed_repositories=("repo/a", "repo/b"),
            current_cycle=2,
            next_cycle_at="2026-11-09T18:10:00Z",
        )

        store.record_status(status)
        result = store.read_status()

        assert result is not None
        assert result.pid == 12345
        assert result.daemon_mode is True
        assert result.state == DaemonState.IDLE
        assert result.poll_interval_seconds == 600
        assert result.allowed_repositories == ("repo/a", "repo/b")
        assert result.current_cycle == 2
        assert result.next_cycle_at == "2026-11-09T18:10:00Z"
        assert result.current_review is None

    def test_record_and_read_reviewing_status(self, tmp_path: Path) -> None:
        state_path = tmp_path / "daemon-status.json"
        store = JsonDaemonRuntimeStateStore(state_path)
        review = ActiveReviewProgress(
            repository="owner/repo",
            pr_number=42,
            pr_title="Add telemetry",
            head_sha="abc1234",
            started_at="2026-11-09T18:05:00Z",
            phase_name="Bug Hunt — Diff",
            phase_index=1,
            total_phases=3,
            subagent_role="engineer",
            current_turn=3,
            max_turns=11,
            last_tool_call="read_file",
            last_tool_args="src/main.py",
        )
        status = DaemonRuntimeStatus(
            pid=12345,
            daemon_mode=True,
            state=DaemonState.REVIEWING,
            updated_at="2026-11-09T18:06:00Z",
            poll_interval_seconds=600,
            allowed_repositories=("owner/repo",),
            current_cycle=1,
            current_review=review,
        )

        store.record_status(status)
        result = store.read_status()

        assert result is not None
        assert result.state == DaemonState.REVIEWING
        assert result.current_review is not None
        assert result.current_review.repository == "owner/repo"
        assert result.current_review.pr_number == 42
        assert result.current_review.phase_name == "Bug Hunt — Diff"
        assert result.current_review.phase_index == 1
        assert result.current_review.total_phases == 3
        assert result.current_review.subagent_role == "engineer"
        assert result.current_review.current_turn == 3
        assert result.current_review.max_turns == 11
        assert result.current_review.last_tool_call == "read_file"
        assert result.current_review.last_tool_args == "src/main.py"

    def test_clear_removes_status_file(self, tmp_path: Path) -> None:
        state_path = tmp_path / "daemon-status.json"
        store = JsonDaemonRuntimeStateStore(state_path)
        status = DaemonRuntimeStatus(
            pid=12345,
            daemon_mode=True,
            state=DaemonState.IDLE,
            updated_at="2026-11-09T18:00:00Z",
            poll_interval_seconds=600,
            allowed_repositories=(),
        )
        store.record_status(status)
        assert state_path.exists()

        store.clear()

        assert not state_path.exists()
        assert store.read_status() is None

    def test_clear_removes_status_but_retains_checkpoints(
        self,
        tmp_path: Path,
    ) -> None:
        state_path = tmp_path / "daemon-status.json"
        store = JsonDaemonRuntimeStateStore(state_path)
        checkpoint = self._checkpoint()

        store.save_checkpoint(checkpoint)
        store.record_status(
            DaemonRuntimeStatus(
                pid=12345,
                daemon_mode=True,
                state=DaemonState.IDLE,
                updated_at="2026-11-09T18:00:00Z",
                poll_interval_seconds=600,
                allowed_repositories=(),
            )
        )

        store.clear()

        assert store.read_status() is None
        expected = self._redacted_checkpoint(checkpoint)
        assert store.read_checkpoint("owner/repo", 42) == expected
        assert store.list_checkpoints() == (expected,)

    def test_atomic_checkpoint_failure_preserves_prior_state(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        state_path = tmp_path / "daemon-status.json"
        store = JsonDaemonRuntimeStateStore(state_path)
        checkpoint = self._checkpoint()
        status = DaemonRuntimeStatus(
            pid=12345,
            daemon_mode=True,
            state=DaemonState.IDLE,
            updated_at="2026-11-09T18:00:00Z",
            poll_interval_seconds=600,
            allowed_repositories=("owner/repo",),
        )
        store.save_checkpoint(checkpoint)
        store.record_status(status)
        before = state_path.read_text(encoding="utf-8")

        monkeypatch.setattr(
            "pr_auto_reviewer.infrastructure.persistence.json_daemon_runtime_state_store.os.replace",
            self._fail_replace,
        )

        with pytest.raises(OSError, match="disk full"):
            store.save_checkpoint(replace(checkpoint, active_elapsed_seconds=99.0))

        assert state_path.read_text(encoding="utf-8") == before
        assert store.read_status() == status
        assert store.read_checkpoint("owner/repo", 42) == self._redacted_checkpoint(
            checkpoint
        )
        assert not state_path.with_suffix(".tmp").exists()

    def test_checkpoint_save_raises_when_atomic_write_fails(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        state_path = tmp_path / "daemon-status.json"
        store = JsonDaemonRuntimeStateStore(state_path)

        monkeypatch.setattr(
            "pr_auto_reviewer.infrastructure.persistence.json_daemon_runtime_state_store.os.replace",
            self._fail_replace,
        )

        with pytest.raises(OSError, match="disk full"):
            store.save_checkpoint(self._checkpoint())
        with pytest.raises(OSError, match="disk full"):
            store.save_checkpoint(self._checkpoint())

    def test_read_discards_malformed_checkpoint_records(
        self,
        tmp_path: Path,
    ) -> None:
        state_path = tmp_path / "daemon-status.json"
        store = JsonDaemonRuntimeStateStore(state_path)
        store.save_checkpoint(self._checkpoint())
        raw = json.loads(state_path.read_text(encoding="utf-8"))
        raw["review_checkpoints"].append({"schema_version": 99})
        state_path.write_text(json.dumps(raw), encoding="utf-8")

        checkpoints = store.list_checkpoints()
        persisted = json.loads(state_path.read_text(encoding="utf-8"))

        assert checkpoints == (self._redacted_checkpoint(self._checkpoint()),)
        assert len(persisted["review_checkpoints"]) == 1
