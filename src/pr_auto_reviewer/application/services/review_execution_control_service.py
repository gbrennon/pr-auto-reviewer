"""Coordinate preparation and cleanup of resumable review executions."""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import datetime

from pr_auto_reviewer.application.ports.outbound.clock_port import ClockPort
from pr_auto_reviewer.application.ports.outbound.review_checkpoint_store_port import (
    ReviewCheckpointStorePort,
)
from pr_auto_reviewer.domain.value_objects.review_checkpoint import ReviewCheckpoint
from pr_auto_reviewer.domain.value_objects.review_checkpoint_update import (
    ReviewCheckpointUpdate,
)
from pr_auto_reviewer.domain.value_objects.review_execution_control import (
    ReviewExecutionControl,
)
from pr_auto_reviewer.domain.value_objects.review_execution_preparation import (
    ReviewExecutionPreparation,
)
from pr_auto_reviewer.domain.value_objects.review_time_policy import ReviewTimePolicy


class ReviewExecutionControlService:
    """Own checkpoint reads, claims, stale-head handling, and finalization."""

    def __init__(
        self,
        checkpoint_store: ReviewCheckpointStorePort,
        clock: ClockPort,
        review_time_policy: ReviewTimePolicy | None = None,
    ) -> None:
        self._checkpoint_store = checkpoint_store
        self._clock = clock
        self._claim_owner = str(uuid.uuid4())
        self._review_time_policy = (
            review_time_policy or ReviewTimePolicy.from_poll_interval(60)
        )

    @property
    def review_time_policy(self) -> ReviewTimePolicy:
        """Return the policy used for fresh checkpoints."""
        return self._review_time_policy

    def update_review_time_policy(self, policy: ReviewTimePolicy) -> None:
        """Apply a reloaded daemon policy to future checkpoints."""
        self._review_time_policy = policy

    def prepare(
        self,
        repository: str,
        pr_number: int,
        head_sha: str,
        current_cycle: int,
        *,
        manual: bool,
    ) -> ReviewExecutionPreparation:
        """Claim a resumable checkpoint or create a fresh execution control."""
        checkpoint = self._matching_checkpoint(repository, pr_number, head_sha)
        if self._is_not_due(checkpoint, current_cycle, manual):
            return ReviewExecutionPreparation(control=None, should_skip=True)
        resumed = checkpoint is not None
        if checkpoint:
            checkpoint = self._resume_checkpoint(
                checkpoint,
                manual,
                current_cycle,
            )
        else:
            fresh = self._new_checkpoint(
                repository,
                pr_number,
                head_sha,
                current_cycle,
            )
            reserve = getattr(self._checkpoint_store, "reserve_checkpoint", None)
            if callable(reserve):
                checkpoint = reserve(fresh, self._claim_owner)
            else:
                self._checkpoint_store.save_checkpoint(
                    fresh,
                    self._claim_owner,
                )
                checkpoint = fresh
            resumed = checkpoint is not None and (
                checkpoint.checkpoint_id != fresh.checkpoint_id
            )
        if checkpoint is None:
            return ReviewExecutionPreparation(control=None, should_skip=True)
        if resumed:
            self._checkpoint_store.save_checkpoint(
                checkpoint,
                self._claim_owner,
            )
        return ReviewExecutionPreparation(
            control=replace(
                self._control_from_checkpoint(checkpoint),
                resumed=resumed,
            ),
            should_skip=False,
        )

    def finalize(
        self,
        control: ReviewExecutionControl | None,
        *,
        paused: bool,
        failed: bool,
        repository: str,
        pr_number: int,
        head_sha: str,
    ) -> None:
        """Retain pauses, release failures, and clear terminal checkpoints."""
        if control is None or paused:
            return
        if failed:
            self._checkpoint_store.release_checkpoint(
                control.checkpoint_id,
                control.claim_owner or self._claim_owner,
            )
            return
        self._checkpoint_store.clear_checkpoint(
            repository,
            pr_number,
            head_sha,
            control.claim_owner or self._claim_owner,
        )

    def checkpoint(
        self,
        control: ReviewExecutionControl,
        update: ReviewCheckpointUpdate,
    ) -> ReviewExecutionControl:
        """Persist the latest conversation state and return updated control."""
        now = self._now()
        elapsed = control.active_elapsed_seconds + max(
            0.0, now - control.segment_start_time
        )
        checkpoint = replace(
            self._checkpoint_from_control(control),
            active_elapsed_seconds=elapsed,
            segment_start_time=now,
            phase_name=update.phase_name,
            phase_index=update.phase_index,
            current_turn=update.current_turn,
            messages=update.messages,
            counters=update.counters,
            tool_evidence=update.tool_evidence,
            aggregate_state=update.aggregate_state,
            pending_terminal_result=update.pending_terminal_result,
            claimed=True,
            claim_owner=control.claim_owner or self._claim_owner,
            turn_state=update.turn_state,
            completed_tool_cycles=update.completed_tool_cycles,
        )
        self._checkpoint_store.save_checkpoint(
            checkpoint,
            control.claim_owner or self._claim_owner,
        )
        return self._control_from_checkpoint(checkpoint)

    def _matching_checkpoint(
        self,
        repository: str,
        pr_number: int,
        head_sha: str,
    ) -> ReviewCheckpoint | None:
        checkpoint = self._checkpoint_store.read_checkpoint(repository, pr_number)
        if checkpoint is None or checkpoint.head_sha == head_sha:
            return checkpoint
        self._checkpoint_store.clear_checkpoint(
            checkpoint.repository,
            checkpoint.pr_number,
            checkpoint.head_sha,
        )
        return None

    def _is_not_due(
        self,
        checkpoint: ReviewCheckpoint | None,
        current_cycle: int,
        manual: bool,
    ) -> bool:
        return checkpoint is not None and not manual and checkpoint.next_resume_cycle > current_cycle

    def _claim_checkpoint(
        self,
        checkpoint: ReviewCheckpoint,
        reclaim: bool,
    ) -> ReviewCheckpoint | None:
        return self._checkpoint_store.claim_checkpoint(
            checkpoint.checkpoint_id,
            self._claim_owner,
            reclaim=reclaim,
        )

    def _resume_checkpoint(
        self,
        checkpoint: ReviewCheckpoint,
        reclaim: bool,
        current_cycle: int,
    ) -> ReviewCheckpoint | None:
        claimed = self._claim_checkpoint(checkpoint, reclaim)
        if claimed is None:
            return None
        next_cycle = max(
            claimed.next_resume_cycle,
            current_cycle + 1,
        )
        return replace(
            claimed,
            segment_start_time=self._now(),
            next_resume_cycle=next_cycle,
            claimed=True,
        )

    def _new_checkpoint(
        self,
        repository: str,
        pr_number: int,
        head_sha: str,
        current_cycle: int,
    ) -> ReviewCheckpoint:
        now = self._now()
        return ReviewCheckpoint(
            checkpoint_id=str(uuid.uuid4()),
            repository=repository,
            pr_number=pr_number,
            head_sha=head_sha,
            review_session=str(uuid.uuid4()),
            review_start_time=now,
            active_elapsed_seconds=0.0,
            segment_start_time=now,
            threshold_seconds=self._review_time_policy.threshold_seconds,
            next_resume_cycle=current_cycle + 1,
            claimed=True,
            claim_owner=self._claim_owner,
        )

    def _checkpoint_from_control(
        self, control: ReviewExecutionControl
    ) -> ReviewCheckpoint:
        checkpoint = control.checkpoint
        if checkpoint is not None:
            return checkpoint
        return ReviewCheckpoint(
            checkpoint_id=control.checkpoint_id,
            repository=control.repository,
            pr_number=control.pr_number,
            head_sha=control.head_sha,
            review_session=control.review_session,
            review_start_time=control.review_start_time,
            active_elapsed_seconds=control.active_elapsed_seconds,
            segment_start_time=control.segment_start_time,
            threshold_seconds=control.threshold_seconds,
            next_resume_cycle=control.next_resume_cycle,
            phase_name=control.phase_name,
            phase_index=control.phase_index,
            current_turn=control.current_turn,
            claimed=True,
            aggregate_state="",
        )

    def _control_from_checkpoint(
        self, checkpoint: ReviewCheckpoint
    ) -> ReviewExecutionControl:
        return ReviewExecutionControl(
            checkpoint_id=checkpoint.checkpoint_id,
            repository=checkpoint.repository,
            pr_number=checkpoint.pr_number,
            head_sha=checkpoint.head_sha,
            review_session=checkpoint.review_session,
            review_start_time=checkpoint.review_start_time,
            active_elapsed_seconds=checkpoint.active_elapsed_seconds,
            segment_start_time=checkpoint.segment_start_time,
            threshold_seconds=checkpoint.threshold_seconds,
            next_resume_cycle=checkpoint.next_resume_cycle,
            phase_name=checkpoint.phase_name,
            phase_index=checkpoint.phase_index,
            current_turn=checkpoint.current_turn,
            checkpoint=checkpoint,
            claim_owner=checkpoint.claim_owner,
        )

    def _now(self) -> float:
        """Normalize clock values to epoch seconds."""
        value = self._clock.now()
        return value.timestamp() if isinstance(value, datetime) else float(value)
