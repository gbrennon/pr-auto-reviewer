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


class TestReviewFindingLifecycleProjection:
    def test_add_review_skips_blank_item_id_lifecycle(self) -> None:
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="reason",
            summary="summary",
            model_used="model",
            items=[_item("")],
        )

        pr = _pr().add_review(review, CommitSha("sha-2"))

        assert pr.lifecycles == ()

    def test_with_derived_lifecycles_skips_blank_item_id(self) -> None:
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="reason",
            summary="summary",
            model_used="model",
            items=[_item(""), _item("item-1")],
        )
        pr = PullRequest(
            id=_pr().id,
            title="Test",
            head_sha=CommitSha("sha-2"),
            reviews=(review,),
        )

        projected = pr.with_derived_lifecycles()

        assert tuple(
            lifecycle.item_id for lifecycle in projected.lifecycles
        ) == ("item-1",)


    def test_apply_audit_result_appends_unknown_lifecycle(self) -> None:
        lifecycle = ReviewFindingLifecycle.first_appearance("item-1", "sha-1").audit(
            "sha-2",
            proof=True,
            explanation="Fixed",
        )

        updated = _pr().apply_audit_result(
            ReviewAuditResult(lifecycles=(lifecycle,))
        )

        assert updated.lifecycles == (lifecycle,)
        assert updated.lifecycles[0].status is ReviewFindingStatus.RESOLVED


    def test_dismiss_review_findings_without_ids_returns_same_aggregate(self) -> None:
        pr = _pr()

        result = pr.dismiss_findings()

        assert result is pr

    def test_latest_review_findings_returns_empty_without_reviews(self) -> None:
        pr = _pr()

        latest_items = pr.latest_review_findings()

        assert latest_items == ()

    def test_latest_review_findings_projects_dismissed_ids(self) -> None:
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="reason",
            summary="summary",
            model_used="model",
            items=[_item("item-1")],
        )
        active = PullRequest(
            id=_pr().id,
            title="Test",
            head_sha=CommitSha("sha-2"),
            reviews=(review,),
        )
        dismissed = PullRequest(
            id=_pr().id,
            title="Test",
            head_sha=CommitSha("sha-2"),
            dismissed_item_ids=frozenset({"item-1"}),
            reviews=(review,),
        )

        active_items = active.latest_review_findings()
        dismissed_items = dismissed.latest_review_findings()

        assert active_items[0].status is ReviewFindingStatus.OPEN
        assert dismissed_items[0].status is ReviewFindingStatus.DISMISSED


    def test_dismiss_review_findings_does_not_append_terminal_transition(self) -> None:
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="reason",
            summary="summary",
            model_used="model",
            items=[_item("item-1")],
        )
        pr = _pr().add_review(review, CommitSha("sha-1"))
        dismissed = pr.dismiss_findings("item-1")

        repeated = dismissed.dismiss_findings("item-1")

        assert repeated.lifecycles[0].status is ReviewFindingStatus.DISMISSED
        assert len(repeated.lifecycles[0].transitions) == len(
            dismissed.lifecycles[0].transitions
        )

    def test_with_derived_lifecycles_reconstructs_dismissed_status(self) -> None:
        item = ReviewFinding(
            id="item-1",
            severity=ItemSeverity.INFO,
            category="style",
            file_path="src/a.py",
            description="suggestion",
            status=ReviewFindingStatus.DISMISSED,
            status_explanation="Dismissed by command",
        )
        review = CodeReview(
            items=[],
            verdict=ReviewVerdict.APPROVED,
            reason="reason",
            summary="summary",
            model_used="model",
            suggestions=[item],
        )
        pr = _pr()
        legacy = PullRequest(
            id=pr.id,
            title=pr.title,
            head_sha=pr.head_sha,
            reviews=(review,),
        )

        projected = legacy.with_derived_lifecycles()

        assert projected.lifecycles[0].status is ReviewFindingStatus.DISMISSED
        assert projected.latest_review_findings()[0].status is ReviewFindingStatus.DISMISSED

    def test_with_derived_lifecycles_reconstructs_open_status(self) -> None:
        item = ReviewFinding(
            id="item-1",
            severity=ItemSeverity.MAJOR,
            category="bug",
            file_path="src/a.py",
            description="finding",
            status=ReviewFindingStatus.OPEN,
            status_explanation="Still present",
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

        assert projected.lifecycles[0].status is ReviewFindingStatus.OPEN
        assert projected.latest_review_findings()[0].status is ReviewFindingStatus.OPEN

    def test_with_derived_lifecycles_preserves_created_status(self) -> None:
        item = ReviewFinding(
            id="item-1",
            severity=ItemSeverity.MAJOR,
            category="bug",
            file_path="src/a.py",
            description="finding",
            status=ReviewFindingStatus.CREATED,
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

        assert projected.lifecycles[0].status is ReviewFindingStatus.CREATED
        assert projected.latest_review_findings()[0].status is ReviewFindingStatus.CREATED


    def test_with_derived_lifecycles_reconstructs_unseen_dismissed_id(self) -> None:
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="reason",
            summary="summary",
            model_used="model",
            items=[_item("item-1")],
        )
        pr = PullRequest(
            id=_pr().id,
            title="Test",
            head_sha=CommitSha("sha-2"),
            dismissed_item_ids=frozenset({"item-2"}),
            reviews=(review,),
        )

        projected = pr.with_derived_lifecycles()

        dismissed = next(
            lifecycle
            for lifecycle in projected.lifecycles
            if lifecycle.item_id == "item-2"
        )
        assert dismissed.status is ReviewFindingStatus.DISMISSED

    def test_with_derived_lifecycles_returns_legacy_pr_without_reviews(self) -> None:
        pr = _pr()

        projected = pr.with_derived_lifecycles()

        assert projected is pr

    def test_with_derived_lifecycles_preserves_existing_projection(self) -> None:
        review = CodeReview(
            items=[],
            verdict=ReviewVerdict.APPROVED,
            reason="reason",
            summary="summary",
            model_used="model",
            suggestions=[_item("suggestion-1")],
        )
        pr = _pr().add_review(review, CommitSha("sha-1"))

        projected = pr.with_derived_lifecycles()

        assert projected is pr

    def test_historical_findings_keeps_blank_id_record(self) -> None:
        review = CodeReview(
            verdict=ReviewVerdict.CHANGES_REQUESTED,
            reason="reason",
            summary="summary",
            model_used="model",
            items=[_item(""), _item("item-1")],
        )
        pr = PullRequest(
            id=_pr().id,
            title="Test",
            head_sha=CommitSha("sha-2"),
            reviews=(review,),
        )

        history = pr.historical_findings()

        assert tuple(item.id for item in history) == ("", "item-1")
