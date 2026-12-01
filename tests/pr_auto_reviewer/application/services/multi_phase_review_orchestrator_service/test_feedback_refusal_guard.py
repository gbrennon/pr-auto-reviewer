from pr_auto_reviewer.domain.value_objects.review_item_rejection import (
    ReviewItemRejection,
)
from pr_auto_reviewer.domain.value_objects.review_item_rejection_kind import (
    ReviewItemRejectionKind,
)

from ._helpers import *


class TestFeedbackRefusalGuard:
    """An inconclusive review re-runs; only a genuine verdict completes."""


    def test_refuted_findings_re_enter_the_feedback_loop(self) -> None:
        plan = ReviewPlan(
            phases=(ReviewPhase(
                phase_id="engineer",
                phase_name="Engineer",
                system_prompt="review",
            ),),
            methodology="test",
        )
        bus = InMemoryCommandBus()
        attempts = iter((
            PhaseResult(
                items=[],
                llm_verdict="approved",
                llm_reason="The reported issues did not survive verification.",
                llm_summary="The change is assessed as correct.",
                rejections=tuple(
                    ReviewItemRejection(
                        raw_item_id=str(index),
                        kind=ReviewItemRejectionKind.VERIFIER_REFUTED,
                        message="Refuted by verification.",
                    )
                    for index in range(3)
                ),
            ),
            PhaseResult(
                items=[_make_review_item("src/main.py", "found later")],
                llm_verdict="changes_requested",
                llm_reason="A genuine issue was confirmed.",
                llm_summary="The change needs correction.",
            ),
        ))
        prompts: list[str] = []

        def phase(command: RunAgentConversationCommand) -> PhaseResult:
            prompts.append(command.system_prompt)
            return next(attempts)

        bus.register(RunAgentConversationCommand, phase)
        bus.register(
            AggregateReviewFindingsCommand,
            lambda command: _code_review(
                verdict=ReviewVerdict.CHANGES_REQUESTED,
                items=list(command.items),
            ),
        )
        bus.register(VerifyFindingsCommand, lambda command: list(command.items))
        orchestrator = _build_orchestrator(
            command_bus=bus,
            tool_factory=lambda *args: object(),
        )

        result = orchestrator.run(RunMultiPhaseReviewCommand(
            plan=plan,
            repo_path=Path("/tmp"),
            changed_files=["src/main.py"],
            model="test",
            review_session="test-session",
        ))

        assert len(result.items) == 1
        assert result.verdict is ReviewVerdict.CHANGES_REQUESTED
        assert len(prompts) == 2
    def test_partial_loss_reenters_feedback_and_returns_richer_retry(self) -> None:
        plan = ReviewPlan(
            phases=(ReviewPhase(
                phase_id="engineer",
                phase_name="Engineer",
                system_prompt="review",
            ),),
            methodology="test",
        )
        first = PhaseResult(
            items=[_make_review_item("src/main.py", "first")],
            llm_verdict="changes_requested",
            llm_reason="One finding survived verification.",
            llm_summary="Partial result.",
            rejections=tuple(
                    ReviewItemRejection(
                        raw_item_id=str(index),
                        kind=ReviewItemRejectionKind.VERIFIER_REFUTED,
                        message="Refuted by verification.",
                    )
                    for index in range(2)
                ),
        )
        second = PhaseResult(
            items=[
                _make_review_item("src/main.py", "first"),
                _make_review_item("src/main.py", "second"),
            ],
            llm_verdict="changes_requested",
            llm_reason="Two findings survived verification.",
            llm_summary="Richer result.",
        )
        attempts = iter((first, second))
        feedback_prompts: list[str] = []
        bus = InMemoryCommandBus()

        def phase(command: RunAgentConversationCommand) -> PhaseResult:
            feedback_prompts.append(command.system_prompt)
            return next(attempts)

        bus.register(RunAgentConversationCommand, phase)
        bus.register(
            AggregateReviewFindingsCommand,
            lambda command: _code_review(
                verdict=ReviewVerdict.CHANGES_REQUESTED,
                items=list(command.items),
            ),
        )
        bus.register(VerifyFindingsCommand, lambda command: list(command.items))
        orchestrator = _build_orchestrator(
            command_bus=bus,
            tool_factory=lambda *args: object(),
            max_tries=2,
        )

        result = orchestrator.run(RunMultiPhaseReviewCommand(
            plan=plan,
            repo_path=Path("/tmp"),
            changed_files=["src/main.py"],
            model="test",
            review_session="test-session",
        ))

        assert [item.description for item in result.items] == ["first", "second"]
        assert "reported" in feedback_prompts[1]
        assert "refuted" in feedback_prompts[1]
        assert "accepted" in feedback_prompts[1]


    def test_genuinely_empty_result_completes_without_feedback_rerun(self) -> None:
        plan = ReviewPlan(
            phases=(ReviewPhase(
                phase_id="engineer",
                phase_name="Engineer",
                system_prompt="review",
            ),),
            methodology="test",
        )
        bus = InMemoryCommandBus()
        bus.register(
            RunAgentConversationCommand,
            lambda command: PhaseResult(
                items=[],
                llm_verdict="approved",
                llm_reason="No issues found",
                llm_summary="No issues found",
            ),
        )
        orchestrator = _build_orchestrator(
            command_bus=bus,
            tool_factory=lambda *args: object(),
        )

        result = orchestrator.run(RunMultiPhaseReviewCommand(
            plan=plan,
            repo_path=Path("/tmp"),
            changed_files=["src/main.py"],
            model="test",
            review_session="test-session",
        ))

        assert result.items == []
        assert result.verdict is ReviewVerdict.APPROVED
        assert result.reason == "No issues found"


    def test_inconclusive_refutation_keeps_trying_then_raises_by_default(self) -> None:
        plan = ReviewPlan(
            phases=(ReviewPhase(
                phase_id="engineer",
                phase_name="Engineer",
                system_prompt="review",
            ),),
            methodology="test",
        )
        bus = InMemoryCommandBus()
        bus.register(
            RunAgentConversationCommand,
            lambda command: PhaseResult(
                items=[],
                llm_verdict="approved",
                llm_reason="Findings refuted against source.",
                llm_summary="No genuine issue was confirmed.",
                rejections=tuple(
                    ReviewItemRejection(
                        raw_item_id=str(index),
                        kind=ReviewItemRejectionKind.VERIFIER_REFUTED,
                        message="Refuted by verification.",
                    )
                    for index in range(2)
                ),
            ),
        )
        orchestrator = _build_orchestrator(
            command_bus=bus,
            tool_factory=lambda *args: object(),
            max_tries=2,
        )

        with _pytest.raises(ReviewVerdictError):
            orchestrator.run(RunMultiPhaseReviewCommand(
                plan=plan,
                repo_path=Path("/tmp"),
                changed_files=["src/main.py"],
                model="test",
                review_session="test-session",
            ))
