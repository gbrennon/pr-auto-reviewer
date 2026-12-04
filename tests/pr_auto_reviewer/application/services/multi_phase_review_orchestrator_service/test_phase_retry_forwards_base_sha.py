from ._helpers import *


class TestPhaseRetryForwardsBaseSha:
    """The PR merge-base reaches the exploration tool factory for each phase."""

    def test_factory_receives_base_sha(self) -> None:
        bus = InMemoryCommandBus()
        seen: dict[str, object] = {}

        def _factory(repo_path, changed_files, base_sha):
            seen["changed_files"] = list(changed_files)
            seen["base_sha"] = base_sha
            return object()

        def _phase_stub(command: RunAgentConversationCommand) -> PhaseResult:
            seen["phase_name"] = command.phase_name
            return PhaseResult(
                items=[],
                llm_verdict="approved",
                llm_reason="No blocking issues.",
                llm_summary="The change is safe.",
                llm_suggestions=[],
                llm_praise=[],
            )
        bus.register(RunAgentConversationCommand, _phase_stub)
        runner = _build_runner(
            command_bus=bus, tool_factory=_factory,
        )
        with _pytest.raises(ReviewVerdictError, match="findings"):
            runner.run(RunMultiPhaseReviewCommand(
                plan=ReviewPlan(
                    phases=(ReviewPhase(
                        phase_id="engineer",
                        phase_name="Bug Hunt — Diff",
                        system_prompt="",
                    ),),
                    methodology="test",
                ),
                repo_path=Path("."),
                changed_files=["src/a.py"],
                model="test-model",
                review_session="test-session",
                base_sha="d896687cafc093f113ade5444f02df98fcfc9042",
            ))

        assert seen["base_sha"] == "d896687cafc093f113ade5444f02df98fcfc9042"
        assert seen["changed_files"] == ["src/a.py"]
        assert seen["phase_name"] == "Bug Hunt — Diff"


    def test_factory_accepts_empty_model_identity(self) -> None:
        bus = InMemoryCommandBus()
        seen: dict[str, str] = {}

        def _factory(repo_path, changed_files, base_sha):
            return object()

        def _phase_stub(command: RunAgentConversationCommand) -> PhaseResult:
            seen["model"] = command.model
            return PhaseResult(
                items=[],
                llm_verdict="approved",
                llm_reason="No blocking issues.",
                llm_summary="The change is safe.",
                llm_suggestions=[],
                llm_praise=[],
            )
        bus.register(RunAgentConversationCommand, _phase_stub)
        runner = _build_runner(
            command_bus=bus, tool_factory=_factory,
        )

        with _pytest.raises(ReviewVerdictError):
            runner.run(RunMultiPhaseReviewCommand(
                plan=ReviewPlan(
                    phases=(ReviewPhase(
                        phase_id="engineer",
                        phase_name="Bug Hunt — Diff",
                        system_prompt="EEP",
                    ),),
                    methodology="test",
                ),
                repo_path=Path("."),
                changed_files=["src/a.py"],
                model="",
                review_session="test-session",
            ))

        assert seen["model"] == ""
