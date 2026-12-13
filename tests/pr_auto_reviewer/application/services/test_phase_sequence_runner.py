from pathlib import Path
from unittest.mock import MagicMock

import pytest

from pr_auto_reviewer.application.services.multi_phase_review_dependencies import (
    MultiPhaseReviewDependencies,
)
from pr_auto_reviewer.application.services.phase_sequence_runner import (
    PhaseSequenceRunner,
)
from pr_auto_reviewer.application.services.phase_sequence_state import (
    PhaseSequenceState,
)
from pr_auto_reviewer.application.services.review_loop_budget import ReviewLoopBudget
from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.exceptions.advisor_blocked_error import (
    AdvisorBlockedError,
)
from pr_auto_reviewer.domain.exceptions.max_turns_exceeded_error import (
    MaxTurnsExceededError,
)
from pr_auto_reviewer.domain.exceptions.review_budget_exhausted_error import (
    ReviewBudgetExhaustedError,
)
from pr_auto_reviewer.domain.messages.commands.run_agent_conversation_command import (
    RunAgentConversationCommand,
)
from pr_auto_reviewer.domain.value_objects.advisor_directive import AdvisorDirective
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.review_execution_context import (
    ReviewExecutionContext,
)
from pr_auto_reviewer.domain.value_objects.review_phase import ReviewPhase
from pr_auto_reviewer.domain.value_objects.review_plan import ReviewPlan
from pr_auto_reviewer.domain.value_objects.sub_agent_grade import SubAgentGrade
from tests.pr_auto_reviewer.application.services.fake_logger import FakeLoggerPort


class TestPhaseSequenceRunner:
    def test_advisor_retry_continues_rejected_conversation_history(self) -> None:
        advisor = MagicMock()
        advisor.assess.side_effect = [
            AdvisorDirective(
                grade=SubAgentGrade.DONT_DO_THIS,
                feedback="redo the assigned review",
                improved_prompt="inspect the complete changeset",
            ),
            AdvisorDirective(grade=SubAgentGrade.ACCEPTABLE),
        ]
        manager = MagicMock()
        manager.brief.return_value = "simplified assignment"
        dependencies = MultiPhaseReviewDependencies(
            command_bus=MagicMock(),
            tool_factory=lambda *_: object(),
            logger=FakeLoggerPort(),
            advisor=advisor,
            manager=manager,
        )
        runner = PhaseSequenceRunner(dependencies)
        run_phase = MagicMock(
            side_effect=[
                PhaseResult(
                    conversation_messages=(
                        ConversationMessage(
                            role="assistant", content="rejected response"
                        ),
                        ConversationMessage(
                            role="tool", content="rejected tool result"
                        ),
                    ),
                ),
                PhaseResult(llm_verdict="approved"),
            ]
        )
        runner._run_phase = run_phase
        phase = ReviewPhase(
            phase_id="engineer",
            phase_name="Engineer Review",
            system_prompt="review",
        )
        plan = ReviewPlan(phases=(phase,), methodology="inspect and verify")
        context = ReviewExecutionContext(
            repo_path=Path("."),
            changed_files=("src/example.py",),
            model="test-model",
        )
        state = PhaseSequenceState(plan, context)

        runner._run_iteration(state, 0, phase, ReviewLoopBudget(2))

        initial_messages = run_phase.call_args_list[0].args[0].continuation_messages
        assert initial_messages == ()
        assert run_phase.call_args_list[1].args[0].continuation_messages == (
            ConversationMessage(role="assistant", content="rejected response"),
            ConversationMessage(role="tool", content="rejected tool result"),
        )

    def test_rerun_command_carries_and_returns_continuation_messages(self) -> None:
        initial_messages = (
            ConversationMessage(role="assistant", content="rejected response"),
            ConversationMessage(role="tool", content="rejected tool result"),
        )
        advisor = MagicMock()
        advisor.assess.side_effect = [
            AdvisorDirective(
                grade=SubAgentGrade.DONT_DO_THIS,
                feedback="redo the assigned review",
            ),
            AdvisorDirective(grade=SubAgentGrade.ACCEPTABLE),
        ]
        manager = MagicMock()
        manager.brief.return_value = "simplified assignment"
        command_bus = MagicMock()
        dispatches: list[RunAgentConversationCommand] = []

        def dispatch(command: object) -> PhaseResult:
            assert isinstance(command, RunAgentConversationCommand)
            dispatches.append(command)
            if len(dispatches) == 1:
                return PhaseResult(conversation_messages=initial_messages)
            return PhaseResult(conversation_messages=command.continuation_messages)

        command_bus.dispatch.side_effect = dispatch
        dependencies = MultiPhaseReviewDependencies(
            command_bus=command_bus,
            tool_factory=lambda *_: object(),
            logger=FakeLoggerPort(),
            advisor=advisor,
            manager=manager,
            max_conversations=2,
            max_advisor_corrections=1,
        )
        runner = PhaseSequenceRunner(dependencies)
        phase = ReviewPhase(
            phase_id="engineer",
            phase_name="Engineer Review",
            system_prompt="review",
        )
        plan = ReviewPlan(phases=(phase,), methodology="inspect and verify")
        context = ReviewExecutionContext(
            repo_path=Path("."),
            changed_files=("src/example.py",),
            model="test-model",
        )
        state = PhaseSequenceState(plan, context)

        result = runner._run_iteration(state, 0, phase, ReviewLoopBudget(2))

        assert dispatches[1].continuation_messages is initial_messages
        assert result.conversation_messages is initial_messages

    def test_budget_exhaustion_stops_before_second_phase_dispatch(self) -> None:
        command_bus = MagicMock()
        command_bus.dispatch.return_value = PhaseResult(llm_verdict="approved")
        tool_factory = MagicMock(return_value=object())
        assembler = MagicMock()
        dependencies = MultiPhaseReviewDependencies(
            command_bus=command_bus,
            tool_factory=tool_factory,
            logger=FakeLoggerPort(),
            max_conversations=1,
            max_phase_attempts=1,
        )
        runner = PhaseSequenceRunner(dependencies, assembler=assembler)
        phases = (
            ReviewPhase(
                phase_id="engineer",
                phase_name="Engineer Review",
                system_prompt="review",
            ),
            ReviewPhase(
                phase_id="architect",
                phase_name="Architect Review",
                system_prompt="review",
            ),
        )
        plan = ReviewPlan(phases=phases, methodology="inspect")
        context = ReviewExecutionContext(
            repo_path=Path("."),
            changed_files=("src/example.py",),
            model="test-model",
        )

        with pytest.raises(ReviewBudgetExhaustedError):
            runner.run(plan, context)

        phase_dispatches = [
            call
            for call in command_bus.dispatch.call_args_list
            if isinstance(call.args[0], RunAgentConversationCommand)
        ]
        assert len(phase_dispatches) == 1
        assert tool_factory.call_count == 1
        assembler.assemble.assert_not_called()

    def test_supplied_budgets_are_fresh_when_runner_is_reused(self) -> None:
        command_bus = MagicMock()
        command_bus.dispatch.return_value = PhaseResult(llm_verdict="approved")
        assembler = MagicMock()
        dependencies = MultiPhaseReviewDependencies(
            command_bus=command_bus,
            tool_factory=lambda *_: object(),
            logger=FakeLoggerPort(),
            max_phase_attempts=1,
        )
        runner = PhaseSequenceRunner(dependencies, assembler=assembler)
        phase = ReviewPhase(
            phase_id="engineer",
            phase_name="Engineer Review",
            system_prompt="review",
        )
        plan = ReviewPlan(phases=(phase,), methodology="inspect")
        context = ReviewExecutionContext(
            repo_path=Path("."),
            changed_files=("src/example.py",),
            model="test-model",
        )
        first_budget = ReviewLoopBudget(1)
        second_budget = ReviewLoopBudget(1)

        runner.run(plan, context, budget=first_budget)
        runner.run(plan, context, budget=second_budget)

        assert first_budget.conversations_started == 1
        assert second_budget.conversations_started == 1
        assert first_budget is not second_budget
        assert first_budget.conversations_started == 1
        assert second_budget.conversations_started == 1
        assert first_budget is not second_budget

    def test_phase_attempts_use_the_phase_limit_only(self) -> None:
        command_bus = MagicMock()
        command_bus.dispatch.side_effect = [
            MaxTurnsExceededError("phase exhausted"),
            PhaseResult(llm_verdict="approved"),
            None,
        ]
        assembler = MagicMock()
        dependencies = MultiPhaseReviewDependencies(
            command_bus=command_bus,
            tool_factory=lambda *_: object(),
            logger=FakeLoggerPort(),
            max_phase_attempts=2,
            max_review_attempts=1,
            max_feedback_attempts=1,
        )
        runner = PhaseSequenceRunner(dependencies, assembler=assembler)
        phase = ReviewPhase(
            phase_id="engineer",
            phase_name="Engineer Review",
            system_prompt="review",
        )
        plan = ReviewPlan(phases=(phase,), methodology="inspect")
        context = ReviewExecutionContext(
            repo_path=Path("."),
            changed_files=("src/example.py",),
            model="test-model",
        )

        runner.run(plan, context, budget=ReviewLoopBudget(2))

        phase_dispatches = [
            call
            for call in command_bus.dispatch.call_args_list
            if isinstance(call.args[0], RunAgentConversationCommand)
        ]
        assert len(phase_dispatches) == 2
    def test_only_accepted_advisor_result_reaches_assembly_and_publication(
        self,
    ) -> None:
        rejected = ReviewFinding(
            severity="major",
            category="style",
            file_path="src/example.py",
            description="rejected finding",
            id="rejected",
        )
        accepted = ReviewFinding(
            severity="major",
            category="style",
            file_path="src/example.py",
            description="accepted finding",
            id="accepted",
        )
        accepted_result = PhaseResult(
            items=[accepted],
            llm_verdict="changes_requested",
        )
        command_bus = MagicMock()
        command_bus.dispatch.side_effect = [
            PhaseResult(items=[rejected]),
            accepted_result,
        ]
        event_bus = MagicMock()
        assembler = MagicMock()
        assembler.assemble.return_value = "assembled"
        advisor = MagicMock()
        advisor.assess.side_effect = [
            AdvisorDirective(
                grade=SubAgentGrade.DONT_DO_THIS,
                feedback="reject the first result",
            ),
            AdvisorDirective(grade=SubAgentGrade.ACCEPTABLE),
        ]
        dependencies = MultiPhaseReviewDependencies(
            command_bus=command_bus,
            tool_factory=lambda *_: object(),
            logger=FakeLoggerPort(),
            advisor=advisor,
            event_bus=event_bus,
            max_advisor_corrections=1,
        )
        runner = PhaseSequenceRunner(dependencies, assembler=assembler)
        phase = ReviewPhase(
            phase_id="engineer",
            phase_name="Engineer Review",
            system_prompt="review",
        )
        plan = ReviewPlan(phases=(phase,), methodology="inspect")
        context = ReviewExecutionContext(
            repo_path=Path("."),
            changed_files=("src/example.py",),
            model="test-model",
        )

        result = runner.run(plan, context)

        assert result == "assembled"
        assert len(assembler.assemble.call_args_list) == 1
        assembled_data, assembled_context, assembled_plan = (
            assembler.assemble.call_args_list[0].args
        )
        assert assembled_context is context
        assert assembled_plan is plan
        assert assembled_data.items == (accepted,)
        assert assembled_data.phase_results == (("engineer", accepted_result),)
        assert rejected not in assembled_data.items

        assert len(event_bus.publish.call_args_list) == 1
        published_event = event_bus.publish.call_args_list[0].args[0]
        assert published_event.phase_name == phase.phase_name
        assert published_event.phase_result is accepted_result
        assert published_event.total_findings == 1

    def test_advisor_continuation_uses_shared_budget_before_dispatch(self) -> None:
        command_bus = MagicMock()
        command_bus.dispatch.return_value = PhaseResult(llm_verdict="approved")
        assembler = MagicMock()
        advisor = MagicMock()
        advisor.assess.return_value = AdvisorDirective(
            grade=SubAgentGrade.DONT_DO_THIS,
            feedback="redo the phase",
        )
        created_tools: list[object] = []

        def tool_factory(*_: object) -> object:
            tool = object()
            created_tools.append(tool)
            return tool

        dependencies = MultiPhaseReviewDependencies(
            command_bus=command_bus,
            tool_factory=tool_factory,
            logger=FakeLoggerPort(),
            advisor=advisor,
            max_conversations=1,
            max_advisor_corrections=1,
        )
        runner = PhaseSequenceRunner(dependencies, assembler=assembler)
        phase = ReviewPhase(
            phase_id="engineer",
            phase_name="Engineer Review",
            system_prompt="review",
        )
        plan = ReviewPlan(phases=(phase,), methodology="inspect")
        context = ReviewExecutionContext(
            repo_path=Path("."),
            changed_files=("src/example.py",),
            model="test-model",
        )

        with pytest.raises(ReviewBudgetExhaustedError):
            runner.run(plan, context)

        assert command_bus.dispatch.call_count == 1
        assert len(created_tools) == 1
        assembler.assemble.assert_not_called()

    def test_phase_exhaustion_resumes_from_checkpoint_with_fresh_phase_budget(
        self,
    ) -> None:
        checkpoint_messages = (
            ConversationMessage(role="assistant", content="inspected files"),
            ConversationMessage(role="tool", content="evidence"),
        )
        checkpoint = PhaseResult(conversation_messages=checkpoint_messages)
        exhausted = MaxTurnsExceededError(
            "phase exhausted",
            checkpoint=checkpoint,
        )
        command_bus = MagicMock()
        dispatches: list[RunAgentConversationCommand] = []

        def dispatch(command: object) -> PhaseResult:
            assert isinstance(command, RunAgentConversationCommand)
            dispatches.append(command)
            if len(dispatches) == 1:
                raise exhausted
            return PhaseResult(
                llm_verdict="approved",
                conversation_messages=command.continuation_messages,
            )

        command_bus.dispatch.side_effect = dispatch
        dependencies = MultiPhaseReviewDependencies(
            command_bus=command_bus,
            tool_factory=lambda *_: object(),
            logger=FakeLoggerPort(),
            max_phase_attempts=2,
            max_conversations=2,
        )
        runner = PhaseSequenceRunner(dependencies)
        phase = ReviewPhase(
            phase_id="engineer",
            phase_name="Engineer Review",
            system_prompt="review",
        )
        plan = ReviewPlan(phases=(phase,), methodology="inspect")
        context = ReviewExecutionContext(
            repo_path=Path("."),
            changed_files=("src/example.py",),
            model="test-model",
        )
        state = PhaseSequenceState(plan, context)
        budget = ReviewLoopBudget(2)

        result = runner._run_iteration(state, 0, phase, budget)

        assert result.conversation_messages == checkpoint_messages
        assert dispatches[1].continuation_messages == checkpoint_messages
        assert budget.conversations_started == 2
    def test_blocked_phase_resumes_from_checkpoint(self) -> None:
        checkpoint_messages = (
            ConversationMessage(role="assistant", content="inspected files"),
            ConversationMessage(role="tool", content="evidence"),
        )
        checkpoint = PhaseResult(conversation_messages=checkpoint_messages)
        blocked = AdvisorBlockedError(
            "advisor blocked",
            checkpoint=checkpoint,
        )
        command_bus = MagicMock()
        dispatches: list[RunAgentConversationCommand] = []

        def dispatch(command: object) -> PhaseResult:
            assert isinstance(command, RunAgentConversationCommand)
            dispatches.append(command)
            if len(dispatches) == 1:
                raise blocked
            return PhaseResult(
                llm_verdict="approved",
                conversation_messages=command.continuation_messages,
            )

        command_bus.dispatch.side_effect = dispatch
        dependencies = MultiPhaseReviewDependencies(
            command_bus=command_bus,
            tool_factory=lambda *_: object(),
            logger=FakeLoggerPort(),
            max_phase_attempts=2,
            max_conversations=2,
        )
        runner = PhaseSequenceRunner(dependencies)
        phase = ReviewPhase(
            phase_id="engineer",
            phase_name="Engineer Review",
            system_prompt="review",
        )
        plan = ReviewPlan(phases=(phase,), methodology="inspect")
        context = ReviewExecutionContext(
            repo_path=Path("."),
            changed_files=("src/example.py",),
            model="test-model",
        )
        state = PhaseSequenceState(plan, context)
        budget = ReviewLoopBudget(2)

        result = runner._run_iteration(state, 0, phase, budget)

        assert result.conversation_messages == checkpoint_messages
        assert dispatches[1].continuation_messages == checkpoint_messages
