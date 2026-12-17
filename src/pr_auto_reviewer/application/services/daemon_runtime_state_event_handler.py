"""DaemonRuntimeStateEventHandler — updates active review progress from domain events."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime

from pr_auto_reviewer.application.ports.outbound.daemon_runtime_state_port import (
    DaemonRuntimeStatePort,
)
from pr_auto_reviewer.domain.messages.events.phase_completed_event import (
    PhaseCompletedEvent,
)
from pr_auto_reviewer.domain.messages.events.review_phase_started_event import (
    ReviewPhaseStartedEvent,
)
from pr_auto_reviewer.domain.messages.events.review_turn_parsed_event import (
    ReviewTurnParsedEvent,
)
from pr_auto_reviewer.domain.value_objects.turn_kind import TurnKind


class DaemonRuntimeStateEventHandler:
    """Consumes domain events to keep daemon telemetry synchronized."""

    _SENSITIVE_PARTS = (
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
    _MAX_TOOL_ARGS_LENGTH = 100

    def __init__(self, state_port: DaemonRuntimeStatePort) -> None:
        self._state_port = state_port

    def handle_phase_started(self, event: ReviewPhaseStartedEvent) -> None:
        """Reset live phase progress when a phase starts or retries."""
        status = self._state_port.read_status()
        if status is None or status.current_review is None:
            return
        updated_review = replace(
            status.current_review,
            phase_name=event.phase_name,
            phase_index=event.phase_index,
            total_phases=event.total_phases,
            subagent_role=event.subagent_role,
            current_turn=0,
            max_turns=event.max_turns,
            last_tool_call="",
            last_tool_args="",
        )
        self._state_port.record_status(
            replace(
                status,
                current_review=updated_review,
                updated_at=datetime.now(UTC).isoformat(),
                cycle_overrun=False,
                pause_reason=None,
                checkpoint_phase_name=None,
                checkpoint_phase_index=None,
                checkpoint_turn=None,
                next_resume_cycle=None,
            )
        )

    def handle_phase_completed(self, event: PhaseCompletedEvent) -> None:
        """Update phase name and findings when a phase completes."""
        status = self._state_port.read_status()
        if status is None or status.current_review is None:
            return
        updated_review = replace(
            status.current_review,
            phase_name=event.phase_name,
        )
        self._state_port.record_status(
            replace(
                status,
                current_review=updated_review,
                updated_at=datetime.now(UTC).isoformat(),
            )
        )

    @classmethod
    def _extract_tool_details(
        cls, event: ReviewTurnParsedEvent, fallback_call: str, fallback_args: str
    ) -> tuple[str, str]:
        if event.result.kind is not TurnKind.TOOL_CALL or not event.result.tool_call:
            return fallback_call, fallback_args
        safe_args = cls._sanitize_tool_value(event.result.tool_call.arguments)
        args_str = json.dumps(safe_args, default=str)
        truncated_args = (
            args_str
            if len(args_str) <= cls._MAX_TOOL_ARGS_LENGTH
            else args_str[: cls._MAX_TOOL_ARGS_LENGTH - 3] + "..."
        )
        return event.result.tool_call.tool_name, truncated_args

    @classmethod
    def _sanitize_tool_value(cls, value: object) -> object:
        if isinstance(value, dict):
            return {
                key: cls._sanitize_tool_value(item)
                for key, item in value.items()
                if not isinstance(key, str)
                or not any(part in key.casefold() for part in cls._SENSITIVE_PARTS)
            }
        if isinstance(value, list):
            return [cls._sanitize_tool_value(item) for item in value]
        if isinstance(value, tuple):
            return tuple(cls._sanitize_tool_value(item) for item in value)
        return value

    def handle_turn_parsed(self, event: ReviewTurnParsedEvent) -> None:
        """Update turn number and tool call details when a turn executes."""
        status = self._state_port.read_status()
        if status is None or status.current_review is None:
            return
        current = status.current_review
        tool_name, tool_args = self._extract_tool_details(
            event, current.last_tool_call, current.last_tool_args
        )
        updated_review = replace(
            current,
            current_turn=event.turn_number,
            last_tool_call=tool_name,
            last_tool_args=tool_args,
        )
        self._state_port.record_status(
            replace(
                status,
                current_review=updated_review,
                updated_at=datetime.now(UTC).isoformat(),
            )
        )
