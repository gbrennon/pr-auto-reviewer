from dataclasses import FrozenInstanceError

import pytest

from pr_auto_reviewer.domain import (
    CodeReview,
    CommitSha,
    ItemSeverity,
    PullRequest,
    PullRequestId,
    ReviewAuditResult,
    ReviewFinding,
    ReviewFindingLifecycle,
    ReviewFindingStatus,
    ReviewFindingTransition,
    ReviewVerdict,
)


def _item(item_id: str, description: str = "finding") -> ReviewFinding:
    return ReviewFinding(
        id=item_id,
        severity=ItemSeverity.MAJOR,
        category="bug",
        file_path="src/a.py",
        description=description,
    )


def _pr() -> PullRequest:
    return PullRequest(
        id=PullRequestId(repository="owner/repo", number=1),
        title="Test",
        head_sha=CommitSha("sha-1"),
    )


class TestReviewFindingLifecycle:
    def test_first_appearance_is_created(self) -> None:
        lifecycle = ReviewFindingLifecycle.first_appearance("item-1", "sha-1")

        assert lifecycle.status is ReviewFindingStatus.CREATED
        assert lifecycle.first_seen_sha == "sha-1"
        assert lifecycle.last_audited_sha == "sha-1"
        assert lifecycle.transitions[0].from_status is None

    def test_lifecycle_rejects_empty_item_id(self) -> None:
        with pytest.raises(ValueError, match="ID"):
            ReviewFindingLifecycle(
                item_id="",
                status=ReviewFindingStatus.CREATED,
                first_seen_sha="sha-1",
                last_audited_sha="sha-1",
                status_explanation="",
            )

    @pytest.mark.parametrize(
        ("first_seen_sha", "last_audited_sha"),
        [("", "sha-1"), ("sha-1", "")],
    )
    def test_lifecycle_rejects_empty_sha(
        self,
        first_seen_sha: str,
        last_audited_sha: str,
    ) -> None:
        with pytest.raises(ValueError, match="SHA"):
            ReviewFindingLifecycle(
                item_id="item-1",
                status=ReviewFindingStatus.CREATED,
                first_seen_sha=first_seen_sha,
                last_audited_sha=last_audited_sha,
                status_explanation="",
            )

    def test_transition_rejects_empty_commit_sha(self) -> None:
        with pytest.raises(ValueError, match="SHA"):
            ReviewFindingTransition(
                from_status=None,
                to_status=ReviewFindingStatus.CREATED,
                commit_sha="",
                explanation="",
            )

    def test_audit_without_proof_opens_item(self) -> None:
        lifecycle = ReviewFindingLifecycle.first_appearance("item-1", "sha-1")

        audited = lifecycle.audit("sha-2", present=True, proof=False, explanation="Still present")

        assert audited.status is ReviewFindingStatus.OPEN
        assert audited.status_explanation == "Still present"
        assert audited.transitions[-1].to_status is ReviewFindingStatus.OPEN

    def test_audit_requires_presence_and_proof_to_resolve_item(self) -> None:
        lifecycle = ReviewFindingLifecycle.first_appearance("item-1", "sha-1")

        audited = lifecycle.audit(
            "sha-2",
            present=False,
            proof=True,
            explanation="The record is absent",
        )

        assert audited.status is ReviewFindingStatus.OPEN

    def test_dismiss_active_lifecycle_records_terminal_transition(self) -> None:
        lifecycle = ReviewFindingLifecycle.first_appearance("item-1", "sha-1")

        dismissed = lifecycle.dismiss("sha-2", explanation="Not actionable")

        assert dismissed.status is ReviewFindingStatus.DISMISSED
        assert dismissed.transitions[-1].from_status is ReviewFindingStatus.CREATED
        assert dismissed.transitions[-1].to_status is ReviewFindingStatus.DISMISSED
        assert dismissed.transitions[-1].commit_sha == "sha-2"
        assert dismissed.transitions[-1].explanation == "Not actionable"

    def test_dismiss_resolved_lifecycle_preserves_terminal_status(self) -> None:
        lifecycle = ReviewFindingLifecycle.first_appearance("item-1", "sha-1")
        resolved = lifecycle.audit("sha-2", proof=True)

        dismissed = resolved.dismiss("sha-3", explanation="Already resolved")

        assert dismissed.status is ReviewFindingStatus.RESOLVED
        assert dismissed.last_audited_sha == "sha-3"
        assert dismissed.transitions[-1].from_status is ReviewFindingStatus.RESOLVED
        assert dismissed.transitions[-1].to_status is ReviewFindingStatus.RESOLVED

    def test_dismiss_dismissed_lifecycle_remains_terminal(self) -> None:
        lifecycle = ReviewFindingLifecycle.first_appearance("item-1", "sha-1")
        dismissed = lifecycle.dismiss("sha-2")

        repeated = dismissed.dismiss("sha-3", explanation="Still dismissed")

        assert repeated.status is ReviewFindingStatus.DISMISSED
        assert repeated.last_audited_sha == "sha-3"
        assert repeated.transitions[-1].from_status is ReviewFindingStatus.DISMISSED
        assert repeated.transitions[-1].to_status is ReviewFindingStatus.DISMISSED

    def test_audit_with_proof_resolves_item(self) -> None:
        lifecycle = ReviewFindingLifecycle.first_appearance("item-1", "sha-1")

        audited = lifecycle.audit("sha-2", proof=True, explanation="Proof confirms fix")

        assert audited.status is ReviewFindingStatus.RESOLVED
        assert audited.transitions[-1].from_status is ReviewFindingStatus.CREATED

    @pytest.mark.parametrize("terminal", [ReviewFindingStatus.RESOLVED, ReviewFindingStatus.DISMISSED])
    def test_terminal_lifecycle_never_reopens(self, terminal: ReviewFindingStatus) -> None:
        lifecycle = ReviewFindingLifecycle.first_appearance("item-1", "sha-1")
        if terminal is ReviewFindingStatus.RESOLVED:
            lifecycle = lifecycle.audit("sha-2", proof=True)
        else:
            lifecycle = lifecycle.dismiss("sha-2")

        audited = lifecycle.audit("sha-3", proof=False, explanation="No new proof")

        assert audited.status is terminal
        assert audited.last_audited_sha == "sha-3"

    def test_lifecycle_is_immutable(self) -> None:
        lifecycle = ReviewFindingLifecycle.first_appearance("item-1", "sha-1")

        with pytest.raises(FrozenInstanceError):
            setattr(lifecycle, "status", ReviewFindingStatus.OPEN)


class TestPullRequestLifecycle:
    def test_add_review_creates_created_lifecycle(self) -> None:
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="reason",
            summary="summary",
            model_used="model",
            items=[_item("item-1")],
        )

        pr = _pr().add_review(review, CommitSha("sha-2"))

        assert pr.lifecycles[0].status is ReviewFindingStatus.CREATED
        assert pr.latest_review_findings()[0].status is ReviewFindingStatus.CREATED

    def test_apply_audit_result_projects_resolved_status(self) -> None:
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="reason",
            summary="summary",
            model_used="model",
            items=[_item("item-1")],
        )
        pr = _pr().add_review(review, CommitSha("sha-1"))
        audited = pr.lifecycles[0].audit(
            "sha-2",
            present=True,
            proof=True,
            explanation="Proof confirms fix",
        )

        updated = pr.apply_audit_result(
            ReviewAuditResult(lifecycles=(audited,))
        )

        assert updated.lifecycles[0].status is ReviewFindingStatus.RESOLVED
        assert updated.latest_review_findings()[0].status is ReviewFindingStatus.RESOLVED
        assert updated.reviews[0].items[0].status is ReviewFindingStatus.OPEN

    def test_apply_audit_result_preserves_dismissed_lifecycle(self) -> None:
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="reason",
            summary="summary",
            model_used="model",
            items=[_item("item-1")],
        )
        pr = _pr().add_review(review, CommitSha("sha-1"))
        dismissed = pr.dismiss_findings("item-1")
        stale = ReviewFindingLifecycle.first_appearance("item-1", "sha-3")

        updated = dismissed.apply_audit_result(
            ReviewAuditResult(lifecycles=(stale,))
        )

        assert updated.lifecycles[0].status is ReviewFindingStatus.DISMISSED
        assert updated.lifecycles[0].last_audited_sha == "sha-3"

    def test_with_derived_lifecycles_reconstructs_terminal_status(self) -> None:
        item = ReviewFinding(
            id="item-1",
            severity=ItemSeverity.MAJOR,
            category="bug",
            file_path="src/a.py",
            description="finding",
            status=ReviewFindingStatus.RESOLVED,
            status_explanation="Proof confirms fix",
        )
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="reason",
            summary="summary",
            model_used="model",
            items=[item],
        )
        pr = _pr()
        legacy = PullRequest(
            id=pr.id,
            title=pr.title,
            head_sha=pr.head_sha,
            reviews=(review,),
        )

        projected = legacy.with_derived_lifecycles()

        assert projected.lifecycles[0].status is ReviewFindingStatus.RESOLVED
        assert projected.latest_review_findings()[0].status is ReviewFindingStatus.RESOLVED

    def test_historical_findings_deduplicate_by_id_and_project_status(self) -> None:
        first = _item("item-1", "first evidence")
        duplicate = _item("item-1", "duplicate evidence")
        first_review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="reason",
            summary="summary",
            model_used="model",
            items=[first],
        )
        second_review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="reason 2",
            summary="summary 2",
            model_used="model",
            items=[duplicate],
        )

        pr = _pr().add_review(first_review, CommitSha("sha-1"))
        pr = pr.add_review(second_review, CommitSha("sha-2"))
        audited = pr.lifecycles[0].audit("sha-3", proof=False, explanation="Open")
        pr = pr.apply_audit_result(ReviewAuditResult(lifecycles=(audited,)))

        history = pr.historical_findings()

        assert len(history) == 1
        assert history[0].description == "first evidence"
        assert history[0].status is ReviewFindingStatus.OPEN
        assert history[0].status_explanation == "Open"

    def test_dismissal_updates_terminal_lifecycle_without_mutating_review(self) -> None:
        item = _item("item-1")
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="reason",
            summary="summary",
            model_used="model",
            items=[item],
        )

        pr = _pr().add_review(review, CommitSha("sha-2"))
        dismissed = pr.dismiss_findings("item-1")

        assert dismissed.lifecycles[0].status is ReviewFindingStatus.DISMISSED
        assert dismissed.historical_findings()[0].status is ReviewFindingStatus.DISMISSED
        assert dismissed.reviews[0].items[0].status is ReviewFindingStatus.OPEN
        assert pr.lifecycles[0].status is ReviewFindingStatus.CREATED
