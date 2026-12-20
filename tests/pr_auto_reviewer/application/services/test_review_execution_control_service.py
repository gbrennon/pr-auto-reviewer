from dataclasses import replace

from pr_auto_reviewer.application.services.review_execution_control_service import (
    ReviewExecutionControlService,
)
from pr_auto_reviewer.domain.value_objects.review_checkpoint import ReviewCheckpoint


class FakeClock:
    def __init__(self, value: float = 100.0) -> None:
        self.value = value

    def now(self) -> float:
        return self.value


class FakeCheckpointStore:
    def __init__(self, checkpoint: ReviewCheckpoint | None = None) -> None:
        self.checkpoint = checkpoint
        self.saved: list[ReviewCheckpoint] = []
        self.released: list[str] = []
        self.cleared: list[tuple[str, int, str]] = []

    def read_checkpoint(
        self, repository: str, pr_number: int
    ) -> ReviewCheckpoint | None:
        if self.checkpoint is None:
            return None
        if (
            self.checkpoint.repository != repository
            or self.checkpoint.pr_number != pr_number
        ):
            return None
        return self.checkpoint

    def claim_checkpoint(
        self,
        checkpoint_id: str,
        owner: str | None = None,
        reclaim: bool = False,
    ) -> ReviewCheckpoint | None:
        if self.checkpoint is None or self.checkpoint.checkpoint_id != checkpoint_id:
            return None
        if self.checkpoint.claimed and not reclaim:
            return None
        self.checkpoint = replace(
            self.checkpoint,
            claimed=True,
            claim_owner=owner or self.checkpoint.claim_owner,
        )
        return self.checkpoint

    def save_checkpoint(
        self,
        checkpoint: ReviewCheckpoint,
        owner: str | None = None,
    ) -> None:
        self.saved.append(checkpoint)
        self.checkpoint = checkpoint

    def release_checkpoint(
        self,
        checkpoint_id: str,
        owner: str | None = None,
    ) -> None:
        self.released.append(checkpoint_id)
        if self.checkpoint is not None and self.checkpoint.checkpoint_id == checkpoint_id:
            self.checkpoint = replace(self.checkpoint, claimed=False)

    def clear_checkpoint(
        self,
        repository: str,
        pr_number: int,
        head_sha: str,
        owner: str | None = None,
    ) -> None:
        self.cleared.append((repository, pr_number, head_sha))
        if self.checkpoint is not None and (
            self.checkpoint.repository,
            self.checkpoint.pr_number,
            self.checkpoint.head_sha,
        ) == (repository, pr_number, head_sha):
            self.checkpoint = None


class AtomicFreshCheckpointStore(FakeCheckpointStore):
    def __init__(self) -> None:
        super().__init__()
        self._reads = 0

    def read_checkpoint(
        self, repository: str, pr_number: int
    ) -> ReviewCheckpoint | None:
        self._reads += 1
        if self._reads <= 2:
            return None
        return super().read_checkpoint(repository, pr_number)

    def reserve_checkpoint(
        self,
        checkpoint: ReviewCheckpoint,
        owner: str | None = None,
    ) -> ReviewCheckpoint | None:
        if self.checkpoint is not None:
            return None
        self.checkpoint = replace(
            checkpoint,
            claimed=True,
            claim_owner=owner or checkpoint.claim_owner,
        )
        return self.checkpoint

    def save_checkpoint(
        self,
        checkpoint: ReviewCheckpoint,
        owner: str | None = None,
    ) -> None:
        raise AssertionError("fresh checkpoint must use atomic reservation")


def checkpoint(*, next_resume_cycle: int = 1, head_sha: str = "sha") -> ReviewCheckpoint:
    return ReviewCheckpoint(
        checkpoint_id="checkpoint-1",
        repository="owner/repo",
        pr_number=1,
        head_sha=head_sha,
        review_session="session-1",
        review_start_time=10.0,
        active_elapsed_seconds=4.0,
        segment_start_time=90.0,
        threshold_seconds=600,
        next_resume_cycle=next_resume_cycle,
    )


def test_manual_prepare_claims_matching_checkpoint_immediately() -> None:
    store = FakeCheckpointStore(checkpoint())
    service = ReviewExecutionControlService(store, FakeClock())

    result = service.prepare("owner/repo", 1, "sha", 99, manual=True)

    assert result.should_skip is False
    assert result.control is not None
    assert result.control.review_session == "session-1"
    assert result.control.active_elapsed_seconds == 4.0
    assert result.control.segment_start_time == 100.0
    assert store.checkpoint is not None
    assert store.checkpoint.segment_start_time == 100.0


def test_daemon_prepare_skips_checkpoint_before_due_cycle() -> None:
    store = FakeCheckpointStore(checkpoint(next_resume_cycle=4))
    service = ReviewExecutionControlService(store, FakeClock())

    result = service.prepare("owner/repo", 1, "sha", 3, manual=False)

    assert result == service.prepare("owner/repo", 1, "sha", 3, manual=False)
    assert result.control is None
    assert result.should_skip is True


def test_prepare_discards_stale_head_and_starts_fresh_control() -> None:
    store = FakeCheckpointStore(checkpoint(head_sha="old"))
    service = ReviewExecutionControlService(store, FakeClock())

    result = service.prepare("owner/repo", 1, "new", 1, manual=True)

    assert result.should_skip is False
    assert result.control is not None
    assert result.control.review_session != "session-1"
    assert store.cleared == [("owner/repo", 1, "old")]


def test_manual_prepare_reclaims_checkpoint_from_previous_coordinator() -> None:
    store = FakeCheckpointStore(
        checkpoint=replace(checkpoint(), claimed=True, claim_owner="previous")
    )
    service = ReviewExecutionControlService(store, FakeClock())

    result = service.prepare("owner/repo", 1, "sha", 99, manual=True)

    assert result.should_skip is False
    assert result.control is not None
    assert result.control.claim_owner != "previous"

def test_fresh_prepare_reserves_only_one_checkpoint_concurrently() -> None:
    store = AtomicFreshCheckpointStore()
    first = ReviewExecutionControlService(store, FakeClock())
    second = ReviewExecutionControlService(store, FakeClock())

    first_result = first.prepare("owner/repo", 1, "sha", 1, manual=True)
    second_result = second.prepare("owner/repo", 1, "sha", 1, manual=True)

    assert first_result.control is not None
    assert second_result.control is None
    assert second_result.should_skip is True


def test_finalize_retains_pause_releases_failure_and_clears_completion() -> None:
    store = FakeCheckpointStore(checkpoint())
    service = ReviewExecutionControlService(store, FakeClock())
    prepared = service.prepare("owner/repo", 1, "sha", 1, manual=True)
    assert prepared.control is not None

    service.finalize(
        prepared.control,
        paused=True,
        failed=False,
        repository="owner/repo",
        pr_number=1,
        head_sha="sha",
    )
    service.finalize(
        prepared.control,
        paused=False,
        failed=True,
        repository="owner/repo",
        pr_number=1,
        head_sha="sha",
    )
    service.finalize(
        prepared.control,
        paused=False,
        failed=False,
        repository="owner/repo",
        pr_number=1,
        head_sha="sha",
    )

    assert store.released == ["checkpoint-1"]
    assert store.cleared[-1] == ("owner/repo", 1, "sha")

def test_daemon_resume_advances_next_resume_cycle() -> None:
    store = FakeCheckpointStore(checkpoint(next_resume_cycle=1))
    service = ReviewExecutionControlService(store, FakeClock())

    result = service.prepare("owner/repo", 1, "sha", 1, manual=False)

    assert result.control is not None
    assert result.control.next_resume_cycle == 2
