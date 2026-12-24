import json
from pathlib import Path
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
from pr_auto_reviewer.domain.exceptions.max_turns_exceeded_error import (
    MaxTurnsExceededError,
)
from pr_auto_reviewer.domain.exceptions.review_budget_exhausted_error import (
    ReviewBudgetExhaustedError,
)
from pr_auto_reviewer.domain.messages.events.review_phase_started_event import (
    ReviewPhaseStartedEvent,
)
from pr_auto_reviewer.domain.value_objects.advisor_directive import AdvisorDirective
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.review_checkpoint import ReviewCheckpoint
from pr_auto_reviewer.domain.value_objects.review_execution_context import (
    ReviewExecutionContext,
)
from pr_auto_reviewer.domain.value_objects.review_execution_control import (
    ReviewExecutionControl,
)
from pr_auto_reviewer.domain.value_objects.review_phase import ReviewPhase
from pr_auto_reviewer.domain.value_objects.review_plan import ReviewPlan
from pr_auto_reviewer.domain.value_objects.sub_agent_grade import SubAgentGrade
from pr_auto_reviewer.infrastructure.event_bus.in_memory_event_bus import (
    InMemoryEventBus,
)
from tests.pr_auto_reviewer.application.services.fake_logger import FakeLoggerPort


class TestPhaseSequenceRunner:
    def test_publishes_phase_started_event_before_running_phase(self) -> None:
        phase = ReviewPhase(
            phase_id="engineer",
            phase_name="Engineer Review",
            system_prompt="review",
        )
        event_bus = InMemoryEventBus()
        events: list[ReviewPhaseStartedEvent] = []
        event_bus.subscribe(ReviewPhaseStartedEvent, events.append)
        dependencies = MultiPhaseReviewDependencies(
            command_bus=MagicMock(),
            tool_factory=lambda *_: object(),
            logger=FakeLoggerPort(),
            event_bus=event_bus,
        )
        runner = PhaseSequenceRunner(dependencies)
        runner._run_phase = MagicMock(
            return_value=PhaseResult(llm_verdict="approved")
        )
        context = ReviewExecutionContext(
            repo_path=Path("."),
            changed_files=("src/example.py",),
            model="test-model",
        )
        plan = ReviewPlan(
            phases=(phase,),
            methodology="inspect",
        )

        state = PhaseSequenceState(plan, context)
        runner._run_iteration(state, 0, phase)

        assert events == [
            ReviewPhaseStartedEvent(
                phase_name="Engineer Review",
                phase_index=0,
                total_phases=1,
                subagent_role="reviewer",
                max_turns=0,
            )
        ]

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

    def test_manager_assignments_reach_each_phase_prompt(self) -> None:
        first = ReviewPhase(
            phase_id="diff",
            phase_name="Diff Review",
            system_prompt="review the diff",
        )
        second = ReviewPhase(
            phase_id="branch",
            phase_name="Branch Review",
            system_prompt="review the branch",
        )
        manager = MagicMock()
        manager.brief.side_effect = (
            "initial focused assignment",
            "next focused assignment",
        )
        dependencies = MultiPhaseReviewDependencies(
            command_bus=MagicMock(),
            tool_factory=lambda *_: object(),
            logger=FakeLoggerPort(),
            manager=manager,
        )
        runner = PhaseSequenceRunner(dependencies)
        runner._run_phase = MagicMock(
            side_effect=(
                PhaseResult(
                    llm_verdict="approved",
                    llm_reason="first complete",
                    llm_summary="first summary",
                ),
                PhaseResult(
                    llm_verdict="approved",
                    llm_reason="second complete",
                    llm_summary="second summary",
                ),
            )
        )
        context = ReviewExecutionContext(
            repo_path=Path("."),
            changed_files=("src/example.py",),
            model="test-model",
        )

        runner.run(
            ReviewPlan(
                phases=(first, second),
                methodology="inspect and verify",
                manager_brief="static plan assignment",
            ),
            context,
        )

        prompts = [call.args[0].prompt for call in runner._run_phase.call_args_list]
        assert "initial focused assignment" in prompts[0]
        assert "next focused assignment" in prompts[1]
        assert "static plan assignment" not in prompts[0]
        assert "static plan assignment" not in prompts[1]
        assert all(
            "src/example.py" in call.kwargs["findings_summary"]
            for call in manager.brief.call_args_list
        )

    def test_static_manager_brief_is_used_without_manager(self) -> None:
        phase = ReviewPhase(
            phase_id="diff",
            phase_name="Diff Review",
            system_prompt="review the diff",
        )
        dependencies = MultiPhaseReviewDependencies(
            command_bus=MagicMock(),
            tool_factory=lambda *_: object(),
            logger=FakeLoggerPort(),
        )
        runner = PhaseSequenceRunner(dependencies)
        runner._run_phase = MagicMock(
            return_value=PhaseResult(
                llm_verdict="approved",
                llm_reason="complete",
                llm_summary="summary",
            )
        )
        context = ReviewExecutionContext(
            repo_path=Path("."),
            changed_files=("src/example.py",),
            model="test-model",
        )
        state = PhaseSequenceState(
            ReviewPlan(
                phases=(phase,),
                methodology="inspect",
                manager_brief="static assignment",
            ),
            context,
        )

        runner._run_iteration(state, 0, phase)

        assert "static assignment" in runner._run_phase.call_args.args[0].prompt

    def test_resume_restores_phase_aggregate_and_phase_index(self) -> None:
        phase_one = ReviewPhase(
            phase_id="branch",
            phase_name="Branch Review",
            system_prompt="review branch",
        )
        phase_two = ReviewPhase(
            phase_id="architecture",
            phase_name="Architecture Review",
            system_prompt="review architecture",
        )
        prior = PhaseResult(
            llm_verdict="changes_requested",
            llm_reason="prior reason",
            llm_summary="prior summary",
            turn_count=4,
            read_file_calls=1,
            read_file_paths=("src/example.py",),
        )
        checkpoint = ReviewCheckpoint(
            checkpoint_id="checkpoint-1",
            repository="owner/repo",
            pr_number=1,
            head_sha="sha",
            review_session="session-1",
            review_start_time=1.0,
            active_elapsed_seconds=2.0,
            segment_start_time=3.0,
            threshold_seconds=600,
            next_resume_cycle=2,
            phase_name="architecture",
            phase_index=1,
            aggregate_state=json.dumps(
                {
                    "items": [],
                    "phase_results": {
                        "branch": {
                            "items": [],
                            "llm_verdict": "changes_requested",
                            "llm_reason": "prior reason",
                            "llm_summary": "prior summary",
                            "llm_suggestions": [],
                            "llm_praise": [],
                            "turn_count": 4,
                            "read_file_calls": 1,
                            "read_file_paths": ["src/example.py"],
                            "run_snippet_calls": 0,
                            "unread_changed_files": [],
                            "skip_reasons": [],
                            "rejections": [],
                            "coverage_gaps": [],
                        }
                    },
                    "next_brief": "continue architecture",
                    "previous_findings": "prior findings",
                }
            ),
        )
        control = ReviewExecutionControl(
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
        )
        command_bus = MagicMock()
        command_bus.dispatch.return_value = PhaseResult(llm_verdict="approved")
        assembler = MagicMock()
        assembler.assemble.return_value = "assembled"
        dependencies = MultiPhaseReviewDependencies(
            command_bus=command_bus,
            tool_factory=lambda *_: object(),
            logger=FakeLoggerPort(),
            max_conversations=5,
        )
        runner = PhaseSequenceRunner(dependencies, assembler=assembler)
        context = ReviewExecutionContext(
            repo_path=Path("."),
            changed_files=("src/example.py",),
            model="test-model",
            review_session="session-1",
            execution_control=control,
        )

        assert runner.run(
            ReviewPlan(
                phases=(phase_one, phase_two),
                methodology="inspect and verify",
            ),
            context,
        ) == "assembled"

        data = assembler.assemble.call_args.args[0]
        assert dict(data.phase_results)["branch"] == prior
        assert data.last_phase_result.llm_verdict == "approved"
        dispatched = next(
            call.args[0]
            for call in command_bus.dispatch.call_args_list
            if hasattr(call.args[0], "phase_index")
        )
        assert dispatched.phase_index == 1
        assert dispatched.review_session == "session-1"

    def test_resume_preserves_review_conversation_budget(self) -> None:
        phase_one = ReviewPhase(
            phase_id="branch",
            phase_name="Branch Review",
            system_prompt="review branch",
        )
        phase_two = ReviewPhase(
            phase_id="architecture",
            phase_name="Architecture Review",
            system_prompt="review architecture",
        )
        checkpoint = ReviewCheckpoint(
            checkpoint_id="checkpoint-1",
            repository="owner/repo",
            pr_number=1,
            head_sha="sha",
            review_session="session-1",
            review_start_time=1.0,
            active_elapsed_seconds=2.0,
            segment_start_time=3.0,
            threshold_seconds=600,
            next_resume_cycle=2,
            phase_name="architecture",
            phase_index=1,
            counters=(("review_conversations", 1),),
        )
        control = ReviewExecutionControl(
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
            checkpoint=checkpoint,
        )
        command_bus = MagicMock()
        assembler = MagicMock()
        assembler.assemble.return_value = "assembled"
        dependencies = MultiPhaseReviewDependencies(
            command_bus=command_bus,
            tool_factory=lambda *_: object(),
            logger=FakeLoggerPort(),
            max_conversations=1,
        )
        runner = PhaseSequenceRunner(dependencies, assembler=assembler)

        with pytest.raises(ReviewBudgetExhaustedError):
            runner.run(
                ReviewPlan(
                    phases=(phase_one, phase_two),
                    methodology="inspect and verify",
                ),
                ReviewExecutionContext(
                    repo_path=Path("."),
                    changed_files=(),
                    model="test-model",
                    review_session="session-1",
                    execution_control=control,
                ),
            )

        command_bus.dispatch.assert_not_called()
        assembler.assemble.assert_not_called()

    def test_phase_budget_exhaustion_does_not_assemble_partial_review(self) -> None:
        dependencies = MultiPhaseReviewDependencies(
            command_bus=MagicMock(),
            tool_factory=lambda *_: object(),
            logger=FakeLoggerPort(),
        )
        assembler = MagicMock()
        runner = PhaseSequenceRunner(dependencies, assembler=assembler)
        runner._run_iteration = MagicMock(
            side_effect=ReviewBudgetExhaustedError("budget exhausted")
        )
        phase = ReviewPhase(
            phase_id="engineer",
            phase_name="Engineer Review",
            system_prompt="review",
        )

        try:
            runner.run(
                ReviewPlan(phases=(phase,), methodology="inspect"),
                ReviewExecutionContext(
                    repo_path=Path("."),
                    changed_files=(),
                    model="test-model",
                ),
            )
        except ReviewBudgetExhaustedError:
            pass
        else:
            raise AssertionError("budget exhaustion must propagate")

        assembler.assemble.assert_not_called()

    def test_max_turn_retry_preserves_transcript_and_evidence(self) -> None:
        phase = ReviewPhase(
            phase_id="engineer",
            phase_name="Engineer Review",
            system_prompt="review",
        )
        plan = ReviewPlan(phases=(phase,), methodology="inspect")
        context = ReviewExecutionContext(
            repo_path=Path("."),
            changed_files=(),
            model="test-model",
        )
        state = PhaseSequenceState(plan, context)
        request = PhaseRunRequest(
            phase=phase,
            prompt="review",
            state=state,
            coverage=(),
            existing_ids=frozenset(),
        )
        messages = (
            ConversationMessage(role="assistant", content="unfinished"),
        )
        command_bus = MagicMock()
        command_bus.dispatch.side_effect = [
            MaxTurnsExceededError(
                "turn budget exhausted",
                conversation_messages=messages,
                turn=17,
                tool_calls=6,
                demands_issued=2,
                read_file_paths=("src/a.py",),
            ),
            PhaseResult(llm_verdict="approved"),
        ]
        dependencies = MultiPhaseReviewDependencies(
            command_bus=command_bus,
            tool_factory=lambda *_: object(),
            logger=FakeLoggerPort(),
            max_retries=2,
        )
        runner = PhaseSequenceRunner(dependencies)

        result = runner._run_phase(request)

        assert result.llm_verdict == "approved"
        retry_request = command_bus.dispatch.call_args_list[1].args[0]
        assert retry_request.continuation_messages == messages
        assert retry_request.continuation_turn == 17
        assert retry_request.continuation_tool_calls == 6
        assert retry_request.continuation_demands_issued == 2
        assert retry_request.continuation_read_file_paths == ("src/a.py",)
