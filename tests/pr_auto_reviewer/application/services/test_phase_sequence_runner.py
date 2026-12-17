from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from pr_auto_reviewer.application.services.multi_phase_review_dependencies import (
    MultiPhaseReviewDependencies,
)
from pr_auto_reviewer.application.services.phase_run_request import PhaseRunRequest
from pr_auto_reviewer.application.services.phase_sequence_runner import (
    PhaseSequenceRunner,
)
from pr_auto_reviewer.application.services.phase_sequence_state import (
    PhaseSequenceState,
)
from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.exceptions.review_pause_requested_error import (
    ReviewPauseRequestedError,
)
from pr_auto_reviewer.domain.exceptions.unparseable_review_response_error import (
    UnparseableReviewResponseError,
)
from pr_auto_reviewer.domain.messages.commands.run_agent_conversation_command import (
    RunAgentConversationCommand,
)
from pr_auto_reviewer.domain.value_objects.advisor_directive import AdvisorDirective
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.phase_sequence_checkpoint import (
    PhaseSequenceCheckpoint,
)
from pr_auto_reviewer.domain.value_objects.review_checkpoint import ReviewCheckpoint
from pr_auto_reviewer.domain.value_objects.review_execution_context import (
    ReviewExecutionContext,
)
from pr_auto_reviewer.domain.value_objects.review_execution_control import (
    ReviewExecutionControl,
)
from pr_auto_reviewer.domain.value_objects.review_interaction_context import (
    ReviewInteractionContext,
)
from pr_auto_reviewer.domain.value_objects.review_pause_outcome import (
    ReviewPauseOutcome,
)
from pr_auto_reviewer.domain.value_objects.review_phase import ReviewPhase
from pr_auto_reviewer.domain.value_objects.review_plan import ReviewPlan
from pr_auto_reviewer.domain.value_objects.sub_agent_grade import SubAgentGrade
from tests.pr_auto_reviewer.application.services.fake_logger import FakeLoggerPort


def _checkpoint(
    *,
    phase_index: int = 0,
    phase_name: str = "Phase",
    completed_phase_results: tuple[PhaseSequenceCheckpoint, ...] = (),
    completed_findings: tuple[ReviewFinding, ...] = (),
) -> ReviewCheckpoint:
    return ReviewCheckpoint(
        schema_version=1,
        repository="owner/repo",
        pr_number=42,
        head_sha="abc123",
        review_session="saved-session",
        review_start_time="2026-12-16T00:00:00+00:00",
        active_elapsed_seconds=21.0,
        current_attempt=0,
        feedback_round=0,
        phase_name=phase_name,
        phase_index=phase_index,
        completed_turn=2,
        conversation_messages=(),
        guardrail_counters=(),
        seen_tool_keys=(),
        replayed_tool_keys=(),
        accumulated_praise=(),
        accumulated_suggestions=(),
        current_turn_state=None,
        completed_phase_results=completed_phase_results,
        completed_findings=completed_findings,
        next_phase_brief=None,
        next_resume_cycle=2,
        checkpoint_id="checkpoint-1",
    )


class _RecordingCommandBus:
    def __init__(self, results: tuple[PhaseResult, ...]) -> None:
        self.commands: list[Any] = []
        self._results = iter(results)

    def register(self, command_type: type, handler: Any) -> None:
        return None

    def dispatch(self, command: Any) -> Any:
        self.commands.append(command)
        if isinstance(command, RunAgentConversationCommand):
            return next(self._results)
        return None


class _PauseCommandBus(_RecordingCommandBus):
    def __init__(self, error: ReviewPauseRequestedError) -> None:
        super().__init__(())
        self.error = error

    def dispatch(self, command: Any) -> Any:
        self.commands.append(command)
        if isinstance(command, RunAgentConversationCommand):
            raise self.error
        return None


class _RecordingEventBus:
    def __init__(self) -> None:
        self.events: list[Any] = []

    def subscribe(self, event_type: type, handler: Any) -> None:
        del event_type, handler

    def publish(self, event: Any) -> None:
        self.events.append(event)


class _Advisor:
    def __init__(self) -> None:
        self._directives = iter(
            (
                AdvisorDirective(
                    grade=SubAgentGrade.DONT_DO_THIS,
                    feedback="redo the assigned review",
                    improved_prompt="inspect the complete changeset",
                ),
                AdvisorDirective(grade=SubAgentGrade.ACCEPTABLE),
            )
        )

    def assess(
        self,
        phase: ReviewPhase,
        assignment: str,
        phase_result: PhaseResult,
        interaction: ReviewInteractionContext,
    ) -> AdvisorDirective:
        return next(self._directives)


class _Assembler:
    def assemble(self, *_args: object) -> object:
        return object()


class TestPhaseSequenceRunner:
    def test_static_manager_brief_skips_initial_manager_call(self) -> None:
        manager = MagicMock()
        dependencies = MultiPhaseReviewDependencies(
            command_bus=MagicMock(),
            tool_factory=lambda *_: object(),
            logger=FakeLoggerPort(),
            manager=manager,
        )
        runner = PhaseSequenceRunner(dependencies)
        phase = ReviewPhase(
            phase_id="engineer",
            phase_name="Engineer Review",
            system_prompt="review",
        )
        plan = ReviewPlan(
            phases=(phase,),
            methodology="inspect and verify",
            manager_brief="static assignment",
        )
        context = ReviewExecutionContext(
            repo_path=Path("."),
            changed_files=("src/example.py",),
            model="test-model",
        )

        assert runner._initial_brief(plan, context) == ""
        manager.brief.assert_not_called()

    def test_advisor_retry_starts_without_rejected_conversation_history(self) -> None:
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

        runner._run_iteration(state, 0, phase)

        assert run_phase.call_args_list[0].args[0].continuation_messages == ()
        assert run_phase.call_args_list[1].args[0].continuation_messages == ()
        corrected_prompt = run_phase.call_args_list[1].args[0].prompt
        assert "inspect the complete changeset" in corrected_prompt
        assert "rejected response" not in corrected_prompt

    def test_resume_skips_completed_phases(self) -> None:
        first = ReviewPhase(
            phase_id="first",
            phase_name="First",
            system_prompt="first",
        )
        second = ReviewPhase(
            phase_id="second",
            phase_name="Second",
            system_prompt="second",
        )
        plan = ReviewPlan(phases=(first, second), methodology="inspect")
        completed = PhaseResult(llm_verdict="approved")
        sequence_checkpoint = PhaseSequenceCheckpoint(
            phase_name="Second",
            phase_index=1,
            completed_turn=2,
            completed_phase_results=(completed,),
            completed_findings=(),
            next_phase_brief="continue",
            accumulated_praise=(),
            accumulated_suggestions=(),
        )
        checkpoint = ReviewCheckpoint(
            schema_version=1,
            repository="owner/repo",
            pr_number=1,
            head_sha="abc",
            review_session="session",
            review_start_time="2026-12-16T00:00:00+00:00",
            active_elapsed_seconds=1.0,
            current_attempt=0,
            feedback_round=0,
            phase_name="Second",
            phase_index=1,
            completed_turn=2,
            conversation_messages=(),
            guardrail_counters=(),
            seen_tool_keys=(),
            replayed_tool_keys=(),
            accumulated_praise=(),
            accumulated_suggestions=(),
            current_turn_state=None,
            completed_phase_results=(sequence_checkpoint,),
            completed_findings=(),
            next_phase_brief="continue",
            next_resume_cycle=1,
        )
        context = ReviewExecutionContext(
            repo_path=Path("."),
            changed_files=(),
            model="test-model",
            execution_control=ReviewExecutionControl(
                repository="owner/repo",
                pr_number=1,
                head_sha="abc",
                review_start_time="2026-12-16T00:00:00+00:00",
                poll_interval_seconds=60,
                threshold_seconds=3600,
                current_cycle=1,
                checkpoint=checkpoint,
            ),
        )
        assembler = MagicMock()
        assembler.assemble.return_value = object()
        runner = PhaseSequenceRunner(
            MultiPhaseReviewDependencies(
                command_bus=MagicMock(),
                tool_factory=lambda *_: object(),
                logger=FakeLoggerPort(),
            ),
            assembler=assembler,
        )
        run_iteration = MagicMock(return_value=PhaseResult(llm_verdict="approved"))
        runner._run_iteration = run_iteration

        runner.run(plan, context)

        assert run_iteration.call_args.args[1] == 1
        assert run_iteration.call_args.args[2] is second

    def test_dispatch_preserves_phase_metadata(self) -> None:
        command_bus = MagicMock()
        dependencies = MultiPhaseReviewDependencies(
            command_bus=command_bus,
            tool_factory=lambda *_: object(),
            logger=FakeLoggerPort(),
        )
        runner = PhaseSequenceRunner(dependencies)
        phase = ReviewPhase(
            phase_id="phase",
            phase_name="Phase",
            system_prompt="review",
        )
        plan = ReviewPlan(phases=(phase,), methodology="inspect")
        state = PhaseSequenceState(
            plan,
            ReviewExecutionContext(
                repo_path=Path("."),
                changed_files=(),
                model="test-model",
            ),
        )
        request = PhaseRunRequest(
            phase=phase,
            prompt="review",
            state=state,
            coverage=(),
            existing_ids=frozenset(),
            phase_index=2,
            total_phases=3,
        )

        runner._dispatch_phase(request, object())

        command = command_bus.dispatch.call_args.args[0]
        assert command.phase_index == 2
        assert command.total_phases == 3

    def test_failed_phase_attempt_records_partial_state_counters(self) -> None:
        logger = FakeLoggerPort()
        error = UnparseableReviewResponseError("unparseable")
        error.partial_metrics = (4, 2, 3)
        command_bus = MagicMock()
        command_bus.dispatch.side_effect = error
        runner = PhaseSequenceRunner(
            MultiPhaseReviewDependencies(
                command_bus=command_bus,
                tool_factory=lambda *_: object(),
                logger=logger,
                max_retries=1,
            )
        )
        phase = ReviewPhase(
            phase_id="phase",
            phase_name="Phase",
            system_prompt="review",
        )
        state = PhaseSequenceState(
            ReviewPlan(phases=(phase,), methodology="inspect"),
            ReviewExecutionContext(
                repo_path=Path("."),
                changed_files=(),
                model="test-model",
            ),
        )
        request = PhaseRunRequest(
            phase=phase,
            prompt="review",
            state=state,
            coverage=(),
            existing_ids=frozenset(),
            phase_index=1,
            total_phases=2,
        )

        with pytest.raises(UnparseableReviewResponseError):
            runner._run_phase(request)

        messages = [
            message
            for level, message in logger.calls
            if level == "info" and "event=phase_attempt" in message
        ]
        assert len(messages) == 1
        assert "turns=4" in messages[0]
        assert "read_file_calls=2" in messages[0]
        assert "run_snippet_calls=3" in messages[0]

    def test_advisor_correction_clears_stale_checkpoint(self) -> None:
        checkpoint = _checkpoint()
        command_bus = _RecordingCommandBus(
            (
                PhaseResult(llm_verdict="approved"),
                PhaseResult(llm_verdict="approved"),
            )
        )
        phase = ReviewPhase(
            phase_id="phase",
            phase_name="Phase",
            system_prompt="review",
        )
        plan = ReviewPlan(phases=(phase,), methodology="inspect")
        context = ReviewExecutionContext(
            repo_path=Path("."),
            changed_files=(),
            model="test-model",
            execution_control=ReviewExecutionControl(
                repository=checkpoint.repository,
                pr_number=checkpoint.pr_number,
                head_sha=checkpoint.head_sha,
                review_start_time=checkpoint.review_start_time,
                poll_interval_seconds=10,
                threshold_seconds=20,
                current_cycle=2,
                checkpoint=checkpoint,
            ),
        )
        runner = PhaseSequenceRunner(
            MultiPhaseReviewDependencies(
                command_bus=command_bus,
                tool_factory=lambda *_: object(),
                logger=FakeLoggerPort(),
                advisor=_Advisor(),
            ),
            assembler=_Assembler(),
        )

        runner.run(plan, context)

        phase_commands = [
            command
            for command in command_bus.commands
            if isinstance(command, RunAgentConversationCommand)
        ]
        assert len(phase_commands) == 2
        assert phase_commands[0].execution_control is not None
        assert phase_commands[1].execution_control is not None
        assert phase_commands[0].execution_control.checkpoint is checkpoint
        assert phase_commands[1].execution_control.checkpoint is None

    def test_restore_rebuilds_prior_findings_context(self) -> None:
        first = ReviewPhase(
            phase_id="first",
            phase_name="First",
            system_prompt="first",
        )
        second = ReviewPhase(
            phase_id="second",
            phase_name="Second",
            system_prompt="second",
        )
        finding = ReviewFinding(
            id="finding-1",
            severity="major",
            category="bug",
            file_path="src/app.py",
            description="Restored finding",
        )
        result = PhaseResult(items=[finding], llm_verdict="changes_requested")
        sequence_checkpoint = PhaseSequenceCheckpoint(
            phase_name=second.phase_name,
            phase_index=1,
            completed_turn=2,
            completed_phase_results=(result,),
            completed_findings=(finding,),
            next_phase_brief="Continue the review.",
            accumulated_praise=(),
            accumulated_suggestions=(),
        )
        plan = ReviewPlan(phases=(first, second), methodology="inspect")
        context = ReviewExecutionContext(
            repo_path=Path("."),
            changed_files=(),
            model="test-model",
        )
        state = PhaseSequenceState(plan, context)

        state.restore(
            _checkpoint(
                phase_index=1,
                phase_name=second.phase_name,
                completed_phase_results=(sequence_checkpoint,),
                completed_findings=(finding,),
            )
        )

        assert state.items == [finding]
        assert state.phase_results == {"first": result}
        assert state.next_brief == "Continue the review."
        assert "Restored finding" in state.previous_findings

    def test_pause_does_not_retry_or_publish_phase_completed_event(self) -> None:
        checkpoint = _checkpoint()
        outcome = ReviewPauseOutcome(
            repository=checkpoint.repository,
            pr_number=checkpoint.pr_number,
            head_sha=checkpoint.head_sha,
            review_start_time=checkpoint.review_start_time,
            elapsed_seconds=checkpoint.active_elapsed_seconds,
            poll_interval_seconds=10,
            threshold_seconds=20,
            pause_reason="review_threshold_exceeded",
            phase_name=checkpoint.phase_name,
            phase_index=checkpoint.phase_index,
            completed_turn=checkpoint.completed_turn,
            checkpoint_id=checkpoint.checkpoint_id,
            checkpoint_state="saved",
            next_resume_cycle=checkpoint.next_resume_cycle,
        )
        error = ReviewPauseRequestedError(checkpoint, outcome)
        command_bus = _PauseCommandBus(error)
        event_bus = _RecordingEventBus()
        phase = ReviewPhase(
            phase_id="phase",
            phase_name="Phase",
            system_prompt="review",
        )
        context = ReviewExecutionContext(
            repo_path=Path("."),
            changed_files=(),
            model="test-model",
            execution_control=ReviewExecutionControl(
                repository=checkpoint.repository,
                pr_number=checkpoint.pr_number,
                head_sha=checkpoint.head_sha,
                review_start_time=checkpoint.review_start_time,
                poll_interval_seconds=10,
                threshold_seconds=20,
                current_cycle=2,
                checkpoint=checkpoint,
            ),
        )
        runner = PhaseSequenceRunner(
            MultiPhaseReviewDependencies(
                command_bus=command_bus,
                tool_factory=lambda *_: object(),
                logger=FakeLoggerPort(),
                event_bus=event_bus,
                max_retries=3,
            ),
            assembler=MagicMock(),
        )

        with pytest.raises(ReviewPauseRequestedError) as raised:
            runner.run(ReviewPlan(phases=(phase,), methodology="inspect"), context)

        assert raised.value is error
        assert (
            len(
                [
                    command
                    for command in command_bus.commands
                    if isinstance(command, RunAgentConversationCommand)
                ]
            )
            == 1
        )
        assert event_bus.events == []
