from __future__ import annotations

from typing import cast

from pr_auto_reviewer.application.dtos.primitive_json import JsonObject, JsonValue
from pr_auto_reviewer.application.dtos.responses.daemon_status_snapshot import (
    DaemonStatusSnapshot,
)
from pr_auto_reviewer.domain.entities.api_access_capability import (
    ApiAccessCapability,
)
from pr_auto_reviewer.domain.value_objects.active_review_progress import (
    ActiveReviewProgress,
)
from pr_auto_reviewer.domain.value_objects.capability_suspension import (
    CapabilitySuspension,
)
from pr_auto_reviewer.domain.value_objects.daemon_runtime_status import (
    DaemonRuntimeStatus,
)
from pr_auto_reviewer.domain.value_objects.daemon_state import DaemonState


class StatusSnapshotMapper:
    """Map primitive status responses into presentation snapshot values."""

    def from_payload(self, payload: JsonObject) -> DaemonStatusSnapshot:
        """Return the domain-shaped snapshot used by presentation renderers."""
        return DaemonStatusSnapshot(
            runtime_status=self._runtime(payload["runtime_status"]),
            daemon_alive=cast(bool, payload["daemon_alive"]),
            allowed_repositories=tuple(
                cast(str, item)
                for item in cast(list[JsonValue], payload["allowed_repositories"])
            ),
            capabilities=self._capabilities(payload["capabilities"]),
        )

    def _runtime(self, value: JsonValue) -> DaemonRuntimeStatus | None:
        if value is None:
            return None
        payload = cast(JsonObject, value)
        review_payload = cast(JsonObject | None, payload["current_review"])
        review = None
        if review_payload is not None:
            review = ActiveReviewProgress(
                repository=cast(str, review_payload["repository"]),
                pr_number=cast(int, review_payload["pr_number"]),
                pr_title=cast(str, review_payload["pr_title"]),
                head_sha=cast(str, review_payload["head_sha"]),
                started_at=cast(str, review_payload["started_at"]),
                phase_name=cast(str, review_payload["phase_name"]),
                phase_index=cast(int, review_payload["phase_index"]),
                total_phases=cast(int, review_payload["total_phases"]),
                subagent_role=cast(str, review_payload["subagent_role"]),
                current_turn=cast(int, review_payload["current_turn"]),
                max_turns=cast(int, review_payload["max_turns"]),
                last_tool_call=cast(str, review_payload["last_tool_call"]),
                last_tool_args=cast(str, review_payload["last_tool_args"]),
            )
        return DaemonRuntimeStatus(
            pid=cast(int, payload["pid"]),
            daemon_mode=cast(bool, payload["daemon_mode"]),
            state=DaemonState(cast(str, payload["state"])),
            updated_at=cast(str, payload["updated_at"]),
            poll_interval_seconds=cast(int, payload["poll_interval_seconds"]),
            allowed_repositories=tuple(
                cast(str, item)
                for item in cast(list[JsonValue], payload["allowed_repositories"])
            ),
            current_cycle=cast(int, payload["current_cycle"]),
            next_cycle_at=cast(str | None, payload["next_cycle_at"]),
            current_review=review,
            last_error=cast(str | None, payload["last_error"]),
            last_error_at=cast(str | None, payload["last_error_at"]),
            review_elapsed_seconds=cast(
                float | None, payload.get("review_elapsed_seconds")
            ),
            review_threshold_seconds=cast(
                int | None, payload.get("review_threshold_seconds")
            ),
            cycle_overrun=cast(bool, payload.get("cycle_overrun", False)),
            pause_reason=cast(str | None, payload.get("pause_reason")),
            checkpoint_phase_name=cast(
                str | None, payload.get("checkpoint_phase_name")
            ),
            checkpoint_phase_index=cast(
                int | None, payload.get("checkpoint_phase_index")
            ),
            checkpoint_turn=cast(int | None, payload.get("checkpoint_turn")),
            resumable_checkpoint_count=cast(
                int, payload.get("resumable_checkpoint_count", 0)
            ),
            next_resume_cycle=cast(int | None, payload.get("next_resume_cycle")),
        )

    def _capabilities(self, value: JsonValue) -> tuple[ApiAccessCapability, ...]:
        capabilities: list[ApiAccessCapability] = []
        for item in cast(list[JsonValue], value):
            payload = cast(JsonObject, item)
            capabilities.append(
                ApiAccessCapability(
                    platform=cast(str, payload["platform"]),
                    role=cast(str, payload["role"]),
                    source_name=cast(str, payload["source_name"]),
                    scope=cast(str, payload["scope"]),
                    suspension=self._suspension(payload["suspension"]),
                )
            )
        return tuple(capabilities)

    def _suspension(self, value: JsonValue) -> CapabilitySuspension | None:
        if value is None:
            return None
        payload = cast(JsonObject, value)
        return CapabilitySuspension(
            suspended_until=cast(float, payload["suspended_until"]),
            resource=cast(str, payload["resource"]),
            remaining=cast(int, payload["remaining"]),
            limit=cast(int, payload["limit"]),
            reason=cast(str, payload["reason"]),
        )
