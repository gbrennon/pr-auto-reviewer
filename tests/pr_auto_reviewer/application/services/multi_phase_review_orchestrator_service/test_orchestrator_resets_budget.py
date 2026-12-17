from tests.pr_auto_reviewer.application.services.fake_logger import FakeLoggerPort

from ._helpers import *


class _BudgetTrackingChatPort:
    def __init__(self) -> None:
        self.calls_started = 0

    def send(
        self,
        messages,
        *,
        purpose,
        session_id,
        structured_output=False,
    ) -> str:
        del messages, purpose, session_id, structured_output
        self.calls_started += 1
        return ""

    def reset_budget(self) -> None:
        self.calls_started = 0


class TestOrchestratorResetsBudgetPerReview:
    """Each review must start with a fresh LLM call budget."""

    def _command(
        self, plan: ReviewPlan
    ) -> RunMultiPhaseReviewCommand:
        return RunMultiPhaseReviewCommand(
            plan=plan,
            repo_path=Path("/tmp"),
            changed_files=["src/main.py"],
            model="test",
            review_session="test-session",
        )

    def test_execute_resets_chat_client_budget_before_running_phases(
        self,
    ) -> None:
        chat_port = _BudgetTrackingChatPort()
        item = _make_review_finding("src/main.py", "found")

        bus = InMemoryCommandBus()
        bus.register(
            RunAgentConversationCommand,
            lambda command: _phase_result(items=[item]),
        )
        bus.register(
            AggregateReviewFindingsCommand,
            lambda command: _code_review(items=list(command.items)),
        )
        bus.register(
            VerifyFindingsCommand,
            lambda command: list(command.items),
        )
        runner = _build_runner(
            command_bus=bus,
            tool_factory=lambda *args: object(),
            chat_client=chat_port,
        )
        plan = ReviewPlan(
            phases=_plan(), methodology="sub-agent-multi-phase"
        )
        chat_port.calls_started = 300

        runner.run(self._command(plan))
        assert chat_port.calls_started == 0

    def test_legacy_keyword_constructor_is_rejected(self) -> None:
        dependencies = MultiPhaseReviewDependencies(
            command_bus=InMemoryCommandBus(),
            tool_factory=lambda *args: object(),
            logger=FakeLoggerPort(),
        )
        with pytest.raises(TypeError):
            MultiPhaseReviewOrchestratorService(
                command_bus=dependencies.command_bus,
                tool_factory=dependencies.tool_factory,
            )

