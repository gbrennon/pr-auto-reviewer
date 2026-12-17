"""JsonDaemonRuntimeStateStore — atomic JSON file persistence for daemon telemetry."""

from __future__ import annotations

import fcntl
import json
import logging
import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

from pr_auto_reviewer.application.ports.outbound.daemon_runtime_state_port import (
    DaemonRuntimeStatePort,
)
from pr_auto_reviewer.domain.value_objects.active_review_progress import (
    ActiveReviewProgress,
)
from pr_auto_reviewer.domain.value_objects.daemon_runtime_status import (
    DaemonRuntimeStatus,
)
from pr_auto_reviewer.domain.value_objects.daemon_state import DaemonState
from pr_auto_reviewer.domain.value_objects.review_checkpoint import ReviewCheckpoint
from pr_auto_reviewer.infrastructure.persistence.review_checkpoint_codec import (
    ReviewCheckpointCodec,
)

logger = logging.getLogger(__name__)


class JsonDaemonRuntimeStateStore(DaemonRuntimeStatePort):
    """Persist daemon telemetry and resumable checkpoints in one JSON file."""

    _CHECKPOINTS_VERSION = 1

    def __init__(self, state_path: Path) -> None:
        self._state_path = state_path
        self._lock_path = state_path.with_suffix(f"{state_path.suffix}.lock")

    def record_status(self, status: DaemonRuntimeStatus) -> None:
        """Atomically serialize status while retaining resumable checkpoints."""
        with self._locked():
            data = self._read_data()
            records = self._checkpoint_payload(data)
            output = self._serialize_status(status)
            self._set_checkpoint_payload(output, records)
            self._atomic_write(output)

    def read_status(self) -> DaemonRuntimeStatus | None:
        """Read and deserialize the daemon runtime status file."""
        if not self._state_path.is_file():
            return None
        try:
            data = self._read_data()
            return self._deserialize_status(data)
        except OSError, json.JSONDecodeError, KeyError, TypeError, ValueError:
            logger.warning(
                "Could not parse daemon status file %s",
                self._state_path,
                exc_info=True,
            )
            return None

    def clear(self) -> None:
        """Remove daemon status while retaining any resumable checkpoints."""
        with self._locked():
            data = self._read_data()
            records = self._checkpoint_payload(data)
            if records:
                self._atomic_write(self._checkpoint_only_payload(records), strict=True)
                return
            try:
                self._state_path.unlink(missing_ok=True)
            except OSError:
                logger.warning(
                    "Could not delete status file %s",
                    self._state_path,
                    exc_info=True,
                )

    def save_checkpoint(self, checkpoint: ReviewCheckpoint) -> None:
        """Insert or replace a checkpoint identified by repository and PR."""
        with self._locked():
            data = self._read_data()
            decoded = self._decoded_checkpoints(data)
            self._rewrite_if_needed(data, decoded)
            records = [
                item
                for item in decoded
                if item.repository != checkpoint.repository
                or item.pr_number != checkpoint.pr_number
            ]
            records.append(checkpoint)
            output = dict(data)
            self._set_checkpoint_payload(
                output,
                [ReviewCheckpointCodec.encode(item) for item in records],
            )
            self._atomic_write(output, strict=True)

    def read_checkpoint(
        self, repository: str, pr_number: int
    ) -> ReviewCheckpoint | None:
        """Read a usable checkpoint for one repository pull request."""
        with self._locked():
            data = self._read_data()
            checkpoints = self._decoded_checkpoints(data)
            self._rewrite_if_needed(data, checkpoints)
            return next(
                (
                    checkpoint
                    for checkpoint in checkpoints
                    if checkpoint.repository == repository
                    and checkpoint.pr_number == pr_number
                ),
                None,
            )

    def claim_checkpoint(
        self,
        repository: str,
        pr_number: int,
        head_sha: str,
        claimant_pid: int,
        cycle: int,
    ) -> ReviewCheckpoint | None:
        """Atomically claim a matching checkpoint for a polling cycle."""
        with self._locked():
            data = self._read_data()
            checkpoints = self._decoded_checkpoints(data)
            self._rewrite_if_needed(data, checkpoints)
            target_index = self._checkpoint_index(checkpoints, repository, pr_number)
            if target_index is None:
                return None
            target = checkpoints[target_index]
            if target.head_sha != head_sha:
                self._write_checkpoint_state(
                    data,
                    [
                        checkpoint
                        for index, checkpoint in enumerate(checkpoints)
                        if index != target_index
                    ],
                )
                return None
            if target.next_resume_cycle > cycle:
                return None
            if (
                target.claimed_by_pid is not None
                and target.claimed_by_pid != claimant_pid
                and self._pid_alive(target.claimed_by_pid)
            ):
                return None
            claimed = replace(
                target,
                claimed_by_pid=claimant_pid,
                next_resume_cycle=cycle,
            )
            checkpoints[target_index] = claimed
            self._write_checkpoint_state(data, checkpoints)
            return claimed

    def clear_checkpoint(self, repository: str, pr_number: int, head_sha: str) -> None:
        """Delete one checkpoint only when its complete identity matches."""
        with self._locked():
            data = self._read_data()
            retained = [
                checkpoint
                for checkpoint in self._decoded_checkpoints(data)
                if not (
                    checkpoint.repository == repository
                    and checkpoint.pr_number == pr_number
                    and checkpoint.head_sha == head_sha
                )
            ]
            self._write_checkpoint_state(data, retained)

    def release_checkpoint(
        self,
        repository: str,
        pr_number: int,
        head_sha: str,
        claimant_pid: int,
    ) -> None:
        """Release one matching claim without deleting its checkpoint."""
        with self._locked():
            data = self._read_data()
            checkpoints = self._decoded_checkpoints(data)
            target_index = self._checkpoint_index(checkpoints, repository, pr_number)
            if target_index is None:
                return
            target = checkpoints[target_index]
            if target.head_sha != head_sha or target.claimed_by_pid != claimant_pid:
                return
            checkpoints[target_index] = replace(target, claimed_by_pid=None)
            self._write_checkpoint_state(data, checkpoints)

    def list_checkpoints(self) -> tuple[ReviewCheckpoint, ...]:
        """Return all usable resumable checkpoints."""
        with self._locked():
            data = self._read_data()
            checkpoints = self._decoded_checkpoints(data)
            self._rewrite_if_needed(data, checkpoints)
            return tuple(checkpoints)

    @contextmanager
    def _locked(self) -> Iterator[None]:
        self._lock_path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock_path.open("a+", encoding="utf-8") as lock_file:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)

    def _read_data(self) -> dict[str, Any]:
        if not self._state_path.is_file():
            return {}
        try:
            data = json.loads(self._state_path.read_text(encoding="utf-8"))
        except OSError, json.JSONDecodeError:
            return {}
        return data if isinstance(data, dict) else {}

    def _atomic_write(self, data: dict[str, Any], *, strict: bool = False) -> None:
        parent = self._state_path.parent
        parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self._state_path.with_suffix(".tmp")
        try:
            tmp_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
            os.replace(tmp_path, self._state_path)
        except OSError:
            if strict:
                raise
            logger.warning(
                "Could not write daemon status to %s",
                self._state_path,
                exc_info=True,
            )
        finally:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                logger.warning(
                    "Could not remove temporary daemon state file %s",
                    tmp_path,
                    exc_info=True,
                )

    def _decoded_checkpoints(self, data: dict[str, Any]) -> list[ReviewCheckpoint]:
        collection_version = data.get("review_checkpoints_schema_version")
        if collection_version is not None and (
            collection_version != self._CHECKPOINTS_VERSION
        ):
            return []
        raw = data.get("review_checkpoints", [])
        if isinstance(raw, dict):
            if raw.get("schema_version") != self._CHECKPOINTS_VERSION:
                return []
            raw = raw.get("items", [])
        if not isinstance(raw, list):
            return []
        checkpoints: list[ReviewCheckpoint] = []
        for item in raw:
            checkpoint = ReviewCheckpointCodec.decode(item)
            if checkpoint is not None:
                checkpoints.append(checkpoint)
        return checkpoints

    def _checkpoint_payload(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        return [
            ReviewCheckpointCodec.encode(checkpoint)
            for checkpoint in self._decoded_checkpoints(data)
        ]

    def _set_checkpoint_payload(
        self,
        data: dict[str, Any],
        records: list[ReviewCheckpoint] | list[dict[str, Any]],
    ) -> None:
        if records:
            encoded = [
                item if isinstance(item, dict) else ReviewCheckpointCodec.encode(item)
                for item in records
            ]
            data["review_checkpoints_schema_version"] = self._CHECKPOINTS_VERSION
            data["review_checkpoints"] = encoded
        else:
            data.pop("review_checkpoints_schema_version", None)
            data.pop("review_checkpoints", None)

    def _write_checkpoint_state(
        self, data: dict[str, Any], checkpoints: list[ReviewCheckpoint]
    ) -> None:
        output = dict(data)
        self._set_checkpoint_payload(output, checkpoints)
        if output:
            self._atomic_write(output, strict=True)
        else:
            try:
                self._state_path.unlink(missing_ok=True)
            except OSError:
                logger.warning(
                    "Could not delete empty daemon state file %s",
                    self._state_path,
                    exc_info=True,
                )
                raise

    def _rewrite_if_needed(
        self, data: dict[str, Any], checkpoints: list[ReviewCheckpoint]
    ) -> None:
        """Discard malformed checkpoint records when a read discovers them."""
        if not self._checkpoint_data_needs_rewrite(data, checkpoints):
            return
        logger.warning(
            "Discarding unusable checkpoint records from %s", self._state_path
        )
        self._write_checkpoint_state(data, checkpoints)

    def _checkpoint_data_needs_rewrite(
        self, data: dict[str, Any], checkpoints: list[ReviewCheckpoint]
    ) -> bool:
        collection_version = data.get("review_checkpoints_schema_version")
        if collection_version is not None and (
            collection_version != self._CHECKPOINTS_VERSION
        ):
            return True
        raw = data.get("review_checkpoints", [])
        if isinstance(raw, dict):
            if raw.get("schema_version") != self._CHECKPOINTS_VERSION:
                return True
            raw = raw.get("items", [])
        if not isinstance(raw, list):
            return True
        canonical = [
            ReviewCheckpointCodec.encode(checkpoint) for checkpoint in checkpoints
        ]
        return raw != canonical

    def _checkpoint_only_payload(self, records: list[dict[str, Any]]) -> dict[str, Any]:
        output: dict[str, Any] = {}
        self._set_checkpoint_payload(output, records)
        return output

    @staticmethod
    def _checkpoint_index(
        checkpoints: list[ReviewCheckpoint],
        repository: str,
        pr_number: int,
    ) -> int | None:
        return next(
            (
                index
                for index, checkpoint in enumerate(checkpoints)
                if checkpoint.repository == repository
                and checkpoint.pr_number == pr_number
            ),
            None,
        )

    @staticmethod
    def _pid_alive(pid: int) -> bool:
        if pid <= 0:
            return False
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        except OSError:
            return False
        return True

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
            "review_elapsed_seconds": status.review_elapsed_seconds,
            "review_threshold_seconds": status.review_threshold_seconds,
            "cycle_overrun": status.cycle_overrun,
            "pause_reason": status.pause_reason,
            "checkpoint_phase_name": status.checkpoint_phase_name,
            "checkpoint_phase_index": status.checkpoint_phase_index,
            "checkpoint_turn": status.checkpoint_turn,
            "resumable_checkpoint_count": status.resumable_checkpoint_count,
            "next_resume_cycle": status.next_resume_cycle,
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
            review_elapsed_seconds=data.get("review_elapsed_seconds"),
            review_threshold_seconds=data.get("review_threshold_seconds"),
            cycle_overrun=bool(data.get("cycle_overrun", False)),
            pause_reason=data.get("pause_reason"),
            checkpoint_phase_name=data.get("checkpoint_phase_name"),
            checkpoint_phase_index=data.get("checkpoint_phase_index"),
            checkpoint_turn=data.get("checkpoint_turn"),
            resumable_checkpoint_count=int(data.get("resumable_checkpoint_count", 0)),
            next_resume_cycle=data.get("next_resume_cycle"),
        )
