from pathlib import Path

from ._helpers import *


class TestOrchestratorCommentedIsFailureMarker:
    """A commented LLM verdict is a pipeline failure, never an outcome."""

    @staticmethod
    def _orchestrator(bus, **kwargs):
        return _build_orchestrator(
            command_bus=bus,
            tool_factory=lambda *args: object(),
            **kwargs,
        )

    @staticmethod
    def _command(plan):
        return RunMultiPhaseReviewCommand(
            plan=plan,
            repo_path=Path("."),
            changed_files=[],
            model="test-model",
            review_session="test-session",
        )

    @staticmethod
    def _plan(*phases):
        return ReviewPlan(
            methodology="review",
            phases=phases,
        )

    def test_legit_llm_verdict_survives_no_items_path(self) -> None:
        bus = InMemoryCommandBus()
        bus.register(
            RunAgentConversationCommand,
            lambda command: _phase_result(
                verdict="approved",
                reason="No critical bugs identified.",
                summary="The change is safe.",
                suggestions=[{"file": "", "line": "", "description": "Add rate limiting."}],
            ),
        )
        orchestrator = self._orchestrator(bus)
        plan = self._plan(ReviewPhase(
            phase_id="advisor",
            phase_name="Advisor",
            system_prompt="x",
        ))

        review = orchestrator.run(self._command(plan))

        assert review.verdict is ReviewVerdict.APPROVED
        assert review.reason
        assert review.summary
        assert review.suggestions

    def test_commented_verdict_raises_instead_of_defaulting(self) -> None:
        bus = InMemoryCommandBus()
        bus.register(
            RunAgentConversationCommand,
            lambda command: PhaseResult(items=[], llm_verdict="commented"),
        )
        orchestrator = self._orchestrator(bus)
        plan = self._plan(ReviewPhase(
            phase_id="advisor",
            phase_name="Advisor",
            system_prompt="x",
        ))

        with _pytest.raises(ReviewVerdictError):
            orchestrator.run(self._command(plan))

    def test_manager_briefs_first_phase_before_it_starts(self) -> None:
        class Manager:
            def brief(self, *args, **kwargs):
                return "Focus exclusively on install scripts."

        bus = InMemoryCommandBus()
        prompts: list[str] = []

        def phase(command):
            prompts.append(command.system_prompt)
            return _phase_result()

        bus.register(RunAgentConversationCommand, phase)
        orchestrator = self._orchestrator(bus, manager=Manager())
        plan = self._plan(ReviewPhase(
            phase_id="engineer",
            phase_name="Bug Hunt — Diff",
            system_prompt="EEP",
        ))

        orchestrator.run(self._command(plan))

        assert "Focus exclusively on install scripts." in prompts[0]

    def test_advisor_backed_non_blocking_grade_accepts_output(self) -> None:
        class Advisor:
            def assess(self, *args, **kwargs):
                return AdvisorDirective(
                    grade=SubAgentGrade.OKOK,
                    feedback="",
                    improved_prompt="",
                )

        bus = InMemoryCommandBus()
        bus.register(RunAgentConversationCommand, lambda command: _phase_result())
        orchestrator = self._orchestrator(bus, advisor=Advisor())
        plan = self._plan(ReviewPhase(
            phase_id="engineer",
            phase_name="Bug Hunt — Diff",
            system_prompt="EEP",
        ))

        review = orchestrator.run(self._command(plan))

        assert review.verdict is ReviewVerdict.APPROVED
        assert review.model_used == "test-model"

    def test_advisor_blocked_grade_restarts_with_grounded_feedback(self) -> None:
        class Advisor:
            def assess(self, *args, **kwargs):
                return AdvisorDirective(
                    grade=SubAgentGrade.DONT_DO_THIS,
                    feedback="drifted off task",
                    improved_prompt="",
                )

        bus = InMemoryCommandBus()
        prompts: list[str] = []

        def phase(command):
            prompts.append(command.system_prompt)
            return _phase_result()

        bus.register(RunAgentConversationCommand, phase)
        orchestrator = self._orchestrator(bus, advisor=Advisor())
        plan = self._plan(ReviewPhase(
            phase_id="engineer",
            phase_name="Bug Hunt — Diff",
            system_prompt="EEP",
        ))

        orchestrator.run(self._command(plan))

        assert any("drifted off task" in prompt for prompt in prompts)

    def test_blocking_finding_from_earlier_phase_controls_final_verdict(self) -> None:
        blocking_item = ReviewItem(
            severity=ItemSeverity.CRITICAL,
            category=IssueCategory.BUG,
            file_path="src/main.py",
            description="Broken validation",
        )
        phase_results = iter((
            _phase_result(
                verdict="changes_requested",
                reason="Blocking issue found.",
                summary="The change needs correction.",
                items=[blocking_item],
            ),
            _phase_result(
                verdict="approved",
                reason="No blocking issues.",
                summary="The change is safe.",
            ),
        ))
        bus = InMemoryCommandBus()
        bus.register(RunAgentConversationCommand, lambda command: next(phase_results))
        bus.register(
            AggregateReviewFindingsCommand,
            lambda command: _code_review(
                verdict=ReviewVerdict.APPROVED,
                items=list(command.items),
            ),
        )
        bus.register(VerifyFindingsCommand, lambda command: list(command.items))
        orchestrator = self._orchestrator(bus)
        plan = self._plan(
            ReviewPhase(
                phase_id="engineer",
                phase_name="Engineer",
                system_prompt="engineer",
            ),
            ReviewPhase(
                phase_id="architect",
                phase_name="Architect",
                system_prompt="architect",
            ),
        )

        result = orchestrator.run(self._command(plan))

        assert result.verdict is ReviewVerdict.CHANGES_REQUESTED
