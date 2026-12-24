"""JsonDaemonRuntimeStateStore — atomic JSON file persistence for daemon telemetry."""

from __future__ import annotations

import fcntl
import json
import logging
import os
from pathlib import Path
from typing import Any

from pr_auto_reviewer.application.ports.outbound.daemon_runtime_state_port import (
    DaemonRuntimeStatePort,
)
from pr_auto_reviewer.application.ports.outbound.review_checkpoint_store_port import (
    ReviewCheckpointStorePort,
)
from pr_auto_reviewer.domain.exceptions.review_checkpoint_claim_lost_error import (
    ReviewCheckpointClaimLostError,
)
from pr_auto_reviewer.domain.value_objects.active_review_progress import (
    ActiveReviewProgress,
)
from pr_auto_reviewer.domain.value_objects.daemon_runtime_status import (
    DaemonRuntimeStatus,
)
from pr_auto_reviewer.domain.value_objects.daemon_state import DaemonState
from pr_auto_reviewer.domain.value_objects.review_checkpoint import ReviewCheckpoint

logger = logging.getLogger(__name__)


class JsonDaemonRuntimeStateStore(DaemonRuntimeStatePort, ReviewCheckpointStorePort):
    """Persists daemon runtime telemetry into an atomically-written JSON file."""

    def __init__(self, state_path: Path) -> None:
        self._state_path = state_path
        self._checkpoint_path = state_path.with_name("review-checkpoints.json")
        self._checkpoint_lock_path = self._checkpoint_path.with_suffix(".lock")

    def record_status(self, status: DaemonRuntimeStatus) -> None:
        """Atomically serialize and write status to disk."""
        data = self._serialize_status(status)
        parent = self._state_path.parent
        parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self._state_path.with_suffix(".tmp")
        try:
            tmp_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
            os.replace(tmp_path, self._state_path)
        except OSError:
            logger.warning(
                "Could not write daemon status to %s",
                self._state_path,
                exc_info=True,
            )

    def read_status(self) -> DaemonRuntimeStatus | None:
        """Read and deserialize the daemon runtime status file."""
        if not self._state_path.is_file():
            return None
        try:
            content = self._state_path.read_text(encoding="utf-8")
            data = json.loads(content)
            return self._deserialize_status(data)
        except (OSError, json.JSONDecodeError, KeyError, ValueError):
            logger.warning(
                "Could not parse daemon status file %s",
                self._state_path,
                exc_info=True,
            )
            return None

    def clear(self) -> None:
        """Remove status file on clean shutdown."""
        try:
            if self._state_path.exists():
                self._state_path.unlink()
        except OSError:
            logger.warning(
                "Could not delete status file %s",
                self._state_path,
                exc_info=True,
            )

    def read_checkpoint(
        self, repository: str, pr_number: int
    ) -> ReviewCheckpoint | None:
        """Read the checkpoint for one pull request."""
        return next(
            (
                self._deserialize_checkpoint(data)
                for data in self._checkpoint_data().values()
                if data.get("repository") == repository
                and int(data.get("pr_number", -1)) == pr_number
            ),
            None,
        )

    def claim_checkpoint(
        self,
        checkpoint_id: str,
        owner: str | None = None,
        reclaim: bool = False,
    ) -> ReviewCheckpoint | None:
        """Claim a checkpoint for one execution owner atomically."""
        self._checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        with self._checkpoint_lock_path.open("a+", encoding="utf-8") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                data = self._checkpoint_data()
                checkpoint_data = data.get(checkpoint_id)
                if checkpoint_data is None:
                    return None
                current_owner = str(checkpoint_data.get("claim_owner", ""))
                if checkpoint_data.get("claimed", False) and (
                    not reclaim
                    and (owner is None or current_owner != owner)
                ):
                    return None
                claimed = dict(checkpoint_data)
                claimed["claimed"] = True
                claimed["claim_owner"] = owner or current_owner
                data[checkpoint_id] = claimed
                self._write_checkpoint_data(data)
                return self._deserialize_checkpoint(claimed)
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def reserve_checkpoint(
        self,
        checkpoint: ReviewCheckpoint,
        owner: str | None = None,
    ) -> ReviewCheckpoint | None:
        """Atomically reserve one fresh checkpoint for a pull request."""
        self._checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        with self._checkpoint_lock_path.open("a+", encoding="utf-8") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                data = self._checkpoint_data()
                stale_ids = {
                    checkpoint_id
                    for checkpoint_id, value in data.items()
                    if value.get("repository") == checkpoint.repository
                    and int(value.get("pr_number", -1)) == checkpoint.pr_number
                    and value.get("head_sha") != checkpoint.head_sha
                }
                for checkpoint_id in stale_ids:
                    del data[checkpoint_id]
                for value in data.values():
                    if (
                        value.get("repository") != checkpoint.repository
                        or int(value.get("pr_number", -1)) != checkpoint.pr_number
                        or value.get("head_sha") != checkpoint.head_sha
                    ):
                        continue
                    current_owner = str(value.get("claim_owner", ""))
                    if value.get("claimed", False) and current_owner != (owner or ""):
                        return None
                    claimed = dict(value)
                    claimed["claimed"] = True
                    claimed["claim_owner"] = owner or current_owner
                    data[str(claimed["checkpoint_id"])] = claimed
                    self._write_checkpoint_data(data)
                    return self._deserialize_checkpoint(claimed)
                data[checkpoint.checkpoint_id] = self._serialize_checkpoint(
                    checkpoint
                )
                self._write_checkpoint_data(data)
                return self._deserialize_checkpoint(data[checkpoint.checkpoint_id])
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def save_checkpoint(
        self,
        checkpoint: ReviewCheckpoint,
        owner: str | None = None,
    ) -> None:
        """Persist a checkpoint when the owner still holds its claim."""
        self._checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        with self._checkpoint_lock_path.open("a+", encoding="utf-8") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                data = self._checkpoint_data()
                current = data.get(checkpoint.checkpoint_id)
                current_owner = str(current.get("claim_owner", "")) if current else ""
                if current is not None and current.get("claimed", False):
                    if owner is None and current_owner:
                        raise ReviewCheckpointClaimLostError(
                            f"Checkpoint {checkpoint.checkpoint_id} is owned by another execution."
                        )
                    if owner is not None and current_owner != owner:
                        raise ReviewCheckpointClaimLostError(
                            f"Checkpoint {checkpoint.checkpoint_id} is owned by another execution."
                        )
                data[checkpoint.checkpoint_id] = self._serialize_checkpoint(checkpoint)
                self._write_checkpoint_data(data)
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def release_checkpoint(
        self,
        checkpoint_id: str,
        owner: str | None = None,
    ) -> None:
        """Release a checkpoint claim when the owner still holds it."""
        self._checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        with self._checkpoint_lock_path.open("a+", encoding="utf-8") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                data = self._checkpoint_data()
                checkpoint_data = data.get(checkpoint_id)
                if checkpoint_data is None:
                    return
                current_owner = str(checkpoint_data.get("claim_owner", ""))
                if checkpoint_data.get("claimed", False) and (
                    owner is None and current_owner
                    or owner is not None and current_owner != owner
                ):
                    return
                released = dict(checkpoint_data)
                released["claimed"] = False
                data[checkpoint_id] = released
                self._write_checkpoint_data(data)
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def clear_checkpoint(
        self,
        repository: str,
        pr_number: int,
        head_sha: str,
        owner: str | None = None,
    ) -> None:
        """Delete a matching checkpoint owned by this execution."""
        self._checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        with self._checkpoint_lock_path.open("a+", encoding="utf-8") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                data = self._checkpoint_data()
                kept = {
                    checkpoint_id: value
                    for checkpoint_id, value in data.items()
                    if not (
                        value.get("repository") == repository
                        and int(value.get("pr_number", -1)) == pr_number
                        and value.get("head_sha") == head_sha
                        and (
                            owner is None
                            or not value.get("claimed", False)
                            or value.get("claim_owner", "") == owner
                        )
                    )
                }
                if kept != data:
                    self._write_checkpoint_data(kept)
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def _checkpoint_data(self) -> dict[str, dict[str, Any]]:
        if not self._checkpoint_path.is_file():
            return {}
        try:
            value = json.loads(self._checkpoint_path.read_text(encoding="utf-8"))
            return value if isinstance(value, dict) else {}
        except (OSError, json.JSONDecodeError):
            logger.warning(
                "Could not parse checkpoint file %s",
                self._checkpoint_path,
                exc_info=True,
            )
            return {}

    def _write_checkpoint_data(self, data: dict[str, dict[str, Any]]) -> None:
        parent = self._checkpoint_path.parent
        parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self._checkpoint_path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(tmp_path, self._checkpoint_path)

    @staticmethod
    def _serialize_checkpoint(checkpoint: ReviewCheckpoint) -> dict[str, Any]:
        return {
            "checkpoint_id": checkpoint.checkpoint_id,
            "repository": checkpoint.repository,
            "pr_number": checkpoint.pr_number,
            "head_sha": checkpoint.head_sha,
            "review_session": checkpoint.review_session,
            "review_start_time": checkpoint.review_start_time,
            "active_elapsed_seconds": checkpoint.active_elapsed_seconds,
            "segment_start_time": checkpoint.segment_start_time,
            "threshold_seconds": checkpoint.threshold_seconds,
            "next_resume_cycle": checkpoint.next_resume_cycle,
            "phase_name": checkpoint.phase_name,
            "phase_index": checkpoint.phase_index,
            "current_turn": checkpoint.current_turn,
            "messages": [list(value) for value in checkpoint.messages],
            "counters": [list(value) for value in checkpoint.counters],
            "tool_evidence": [list(value) for value in checkpoint.tool_evidence],
            "aggregate_state": checkpoint.aggregate_state,
            "pending_terminal_result": [
                list(value) for value in checkpoint.pending_terminal_result
            ],
            "claimed": checkpoint.claimed,
            "claim_owner": checkpoint.claim_owner,
            "turn_state": checkpoint.turn_state,
            "completed_tool_cycles": checkpoint.completed_tool_cycles,
        }

    @staticmethod
    def _deserialize_checkpoint(data: dict[str, Any]) -> ReviewCheckpoint:
        return ReviewCheckpoint(
            checkpoint_id=str(data["checkpoint_id"]),
            repository=str(data["repository"]),
            pr_number=int(data["pr_number"]),
            head_sha=str(data["head_sha"]),
            review_session=str(data["review_session"]),
            review_start_time=float(data["review_start_time"]),
            active_elapsed_seconds=float(data["active_elapsed_seconds"]),
            segment_start_time=float(data["segment_start_time"]),
            threshold_seconds=int(data["threshold_seconds"]),
            next_resume_cycle=int(data["next_resume_cycle"]),
            phase_name=str(data.get("phase_name", "")),
            phase_index=int(data.get("phase_index", 0)),
            current_turn=int(data.get("current_turn", 0)),
            messages=tuple(tuple(value) for value in data.get("messages", [])),
            counters=tuple(tuple(value) for value in data.get("counters", [])),
            tool_evidence=tuple(
                tuple(value) for value in data.get("tool_evidence", [])
            ),
            aggregate_state=str(data.get("aggregate_state", "")),
            pending_terminal_result=tuple(
                tuple(value) for value in data.get("pending_terminal_result", [])
            ),
            claimed=bool(data.get("claimed", False)),
            claim_owner=str(data.get("claim_owner", "")),
            turn_state=str(data.get("turn_state", "awaiting_model_turn")),
            completed_tool_cycles=int(data.get("completed_tool_cycles", 0)),
        )

    @classmethod
    def _serialize_status(cls, status: DaemonRuntimeStatus) -> dict[str, Any]:
        data: dict[str, Any] = {
            "pid": status.pid,
            "daemon_mode": status.daemon_mode,
            "state": status.state.value,
            "updated_at": status.updated_at,
            "poll_interval_seconds": status.poll_interval_seconds,
            "allowed_repositories": list(status.allowed_repositories),
            "current_cycle": status.current_cycle,
            "next_cycle_at": status.next_cycle_at,
            "last_error": status.last_error,
            "last_error_at": status.last_error_at,
            "current_review": None,
        }
        review = status.current_review
        if review is not None:
            data["current_review"] = {
                "repository": review.repository,
                "pr_number": review.pr_number,
                "pr_title": review.pr_title,
                "head_sha": review.head_sha,
                "started_at": review.started_at,
                "phase_name": review.phase_name,
                "phase_index": review.phase_index,
                "total_phases": review.total_phases,
                "subagent_role": review.subagent_role,
                "current_turn": review.current_turn,
                "max_turns": review.max_turns,
                "last_tool_call": review.last_tool_call,
                "last_tool_args": review.last_tool_args,
                "lifecycle_state": review.lifecycle_state,
                "activity_message": review.activity_message,
            }
        return data

    @classmethod
    def _deserialize_status(cls, data: dict[str, Any]) -> DaemonRuntimeStatus:
        review_data = data.get("current_review")
        review = None
        if isinstance(review_data, dict):
            review = ActiveReviewProgress(
                repository=str(review_data.get("repository", "")),
                pr_number=int(review_data.get("pr_number", 0)),
                pr_title=str(review_data.get("pr_title", "")),
                head_sha=str(review_data.get("head_sha", "")),
                started_at=str(review_data.get("started_at", "")),
                phase_name=str(review_data.get("phase_name", "")),
                phase_index=int(review_data.get("phase_index", 0)),
                total_phases=int(review_data.get("total_phases", 0)),
                subagent_role=str(review_data.get("subagent_role", "")),
                current_turn=int(review_data.get("current_turn", 0)),
                max_turns=int(review_data.get("max_turns", 0)),
                last_tool_call=str(review_data.get("last_tool_call", "")),
                last_tool_args=str(review_data.get("last_tool_args", "")),
                lifecycle_state=str(review_data.get("lifecycle_state", "reviewing")),
                activity_message=str(review_data.get("activity_message", "")),
            )
        allowed = tuple(data.get("allowed_repositories", []))
        return DaemonRuntimeStatus(
            pid=int(data["pid"]),
            daemon_mode=bool(data.get("daemon_mode", True)),
            state=DaemonState(data["state"]),
            updated_at=str(data["updated_at"]),
            poll_interval_seconds=int(data["poll_interval_seconds"]),
            allowed_repositories=allowed,
            current_cycle=int(data.get("current_cycle", 0)),
            next_cycle_at=data.get("next_cycle_at"),
            current_review=review,
            last_error=data.get("last_error"),
            last_error_at=data.get("last_error_at"),
        )
