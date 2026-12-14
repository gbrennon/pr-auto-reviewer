from pathlib import Path

import pytest

from pr_auto_reviewer.application.services.multi_phase_review_dependencies import (
    MultiPhaseReviewDependencies,
)
from pr_auto_reviewer.application.services.phase_adjudication_request import (
    PhaseAdjudicationRequest,
)
from pr_auto_reviewer.application.services.phase_adjudicator import PhaseAdjudicator
from pr_auto_reviewer.domain.entities.engineer_agent import EngineerAgent
from pr_auto_reviewer.domain.exceptions.review_budget_exhausted_error import (
    ReviewBudgetExhaustedError,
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
from pr_auto_reviewer.domain.value_objects.sub_agent_grade import SubAgentGrade
from tests.pr_auto_reviewer.application.services.fake_logger import FakeLoggerPort


class SequencedAdvisor:
    def __init__(self, directives: list[AdvisorDirective]) -> None:
        self._directives = iter(directives)

    def assess(
        self,
        phase: ReviewPhase,
        assignment: str,
        phase_result: PhaseResult,
        interaction: object,
    ) -> AdvisorDirective:
        del phase, assignment, phase_result, interaction
        return next(self._directives)


class RecordingAdvisor:
    def __init__(self, directives: list[AdvisorDirective]) -> None:
        self._directives = iter(directives)
        self.assessed_messages: list[tuple[ConversationMessage, ...]] = []
        self.assessed_results: list[PhaseResult] = []
    def assess(
        self,
        phase: ReviewPhase,
        assignment: str,
        phase_result: PhaseResult,
        interaction: object,
    ) -> AdvisorDirective:
        del phase, assignment, interaction
        self.assessed_messages.append(phase_result.conversation_messages)
        self.assessed_results.append(phase_result)
        return next(self._directives)


class RecordingManager:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def brief(self, *, findings_summary: str, **_: object) -> str:
        self.calls.append(findings_summary)
        return "simplified assignment"


class TestPhaseAdjudicator:
    def _request(
        self,
        advisor: SequencedAdvisor | RecordingAdvisor,
        manager: RecordingManager,
        results: list[PhaseResult],
        max_advisor_corrections: int = 3,
        initial_result: PhaseResult | None = None,
    ) -> tuple[PhaseAdjudicator, PhaseAdjudicationRequest]:
        dependencies = MultiPhaseReviewDependencies(
            command_bus=object(),
            tool_factory=lambda *_: object(),
            logger=FakeLoggerPort(),
            advisor=advisor,
            manager=manager,
            max_advisor_corrections=max_advisor_corrections,
        )
        context = ReviewExecutionContext(
            repo_path=Path("."),
            changed_files=("src/example.py",),
            model="test-model",
        )
        rerun_results = iter(results)

        def rerun(
            _: str,
            __: frozenset[str],
            ___: tuple[ConversationMessage, ...] = (),
        ) -> PhaseResult:
            return next(rerun_results)

        request = PhaseAdjudicationRequest(
            phase_result=initial_result or PhaseResult(),
            context=context,
            prompt="original prompt",
            assignment="original assignment",
            rerun=rerun,
        )
        return PhaseAdjudicator(dependencies), request

    def test_replans_d_grade_until_subagent_is_acceptable(self) -> None:
        manager = RecordingManager()
        adjudicator, request = self._request(
            SequencedAdvisor(
                [
                    AdvisorDirective(
                        grade=SubAgentGrade.WHATEVER,
                        feedback="narrow the task",
                    ),
                    AdvisorDirective(grade=SubAgentGrade.ACCEPTABLE),
                ]
            ),
            manager,
            [PhaseResult(items=["corrected finding"])],
        )

        result = adjudicator.adjudicate(
            ReviewPhase(
                phase_id="engineer",
                phase_name="Engineer Review",
                system_prompt="review",
                role=EngineerAgent(),
            ),
            request,
        )

        assert result.items == ["corrected finding"]
        assert len(manager.calls) == 1
        assert "Advisor grade: whatever" in manager.calls[0]
        assert "narrow the task" in manager.calls[0]
        assert "original prompt" in manager.calls[0]
        assert "Analyze the failed response" in manager.calls[0]

    def test_raises_after_bounded_bad_grades(self) -> None:
        manager = RecordingManager()
        adjudicator, request = self._request(
            SequencedAdvisor(
                [
                    AdvisorDirective(grade=SubAgentGrade.DONT_DO_THIS),
                    AdvisorDirective(grade=SubAgentGrade.WHATEVER),
                    AdvisorDirective(grade=SubAgentGrade.DONT_DO_THIS),
                ]
            ),
            manager,
            [PhaseResult(), PhaseResult()],
            max_advisor_corrections=2,
        )

        with pytest.raises(ReviewBudgetExhaustedError, match="Engineer Review"):
            adjudicator.adjudicate(
                ReviewPhase(
                    phase_id="engineer",
                    phase_name="Engineer Review",
                    system_prompt="review",
                    role=EngineerAgent(),
                ),
                request,
            )

        assert len(manager.calls) == 2

    def test_advisor_correction_limit_raises_after_one_rerun(self) -> None:
        advisor = SequencedAdvisor(
            [
                AdvisorDirective(grade=SubAgentGrade.DONT_DO_THIS),
                AdvisorDirective(grade=SubAgentGrade.WHATEVER),
            ]
        )
        manager = RecordingManager()
        dependencies = MultiPhaseReviewDependencies(
            command_bus=object(),
            tool_factory=lambda *_: object(),
            logger=FakeLoggerPort(),
            advisor=advisor,
            manager=manager,
            max_advisor_corrections=1,
        )
        context = ReviewExecutionContext(
            repo_path=Path("."),
            changed_files=("src/example.py",),
            model="test-model",
        )
        rerun_calls = 0

        def rerun(
            _: str,
            __: frozenset[str],
            ___: tuple[ConversationMessage, ...] = (),
        ) -> PhaseResult:
            nonlocal rerun_calls
            rerun_calls += 1
            return PhaseResult()

        request = PhaseAdjudicationRequest(
            phase_result=PhaseResult(),
            context=context,
            prompt="original prompt",
            assignment="original assignment",
            rerun=rerun,
        )

        with pytest.raises(ReviewBudgetExhaustedError, match="Engineer Review"):
            PhaseAdjudicator(dependencies).adjudicate(
                ReviewPhase(
                    phase_id="engineer",
                    phase_name="Engineer Review",
                    system_prompt="review",
                    role=EngineerAgent(),
                ),
                request,
            )

        assert rerun_calls == 1
        assert len(manager.calls) == 1

    def test_advisor_rerun_preserves_prior_tool_evidence(self) -> None:
        advisor = RecordingAdvisor(
            [
                AdvisorDirective(grade=SubAgentGrade.DONT_DO_THIS),
                AdvisorDirective(grade=SubAgentGrade.ACCEPTABLE),
            ]
        )
        manager = RecordingManager()
        initial_result = PhaseResult(
            read_file_calls=10,
            read_file_paths=("first.py",),
            run_snippet_calls=3,
            unread_changed_files=("second.py",),
            coverage_gaps=("second.py",),
        )
        rerun_result = PhaseResult(
            read_file_calls=8,
            read_file_paths=("second.py",),
            run_snippet_calls=0,
            unread_changed_files=("first.py",),
            coverage_gaps=("first.py",),
        )
        adjudicator, request = self._request(
            advisor,
            manager,
            [rerun_result],
            initial_result=initial_result,
        )

        result = adjudicator.adjudicate(
            ReviewPhase(
                phase_id="engineer",
                phase_name="Engineer Review",
                system_prompt="review",
                role=EngineerAgent(),
            ),
            request,
        )

        assert result.read_file_calls == 18
        assert result.read_file_paths == ("first.py", "second.py")
        assert result.run_snippet_calls == 3
        assert result.unread_changed_files == ()
        assert result.coverage_gaps == ()
        assert advisor.assessed_results[1].run_snippet_calls == 3

    def test_passes_all_phase_messages_to_rerun_callback(self) -> None:
        initial_messages = (
            ConversationMessage(role="assistant", content="first response"),
            ConversationMessage(role="tool", content="first tool result"),
        )
        advisor = SequencedAdvisor(
            [
                AdvisorDirective(
                    grade=SubAgentGrade.DONT_DO_THIS,
                    feedback="redo the assigned review",
                ),
                AdvisorDirective(grade=SubAgentGrade.ACCEPTABLE),
            ]
        )
        manager = RecordingManager()
        dependencies = MultiPhaseReviewDependencies(
            command_bus=object(),
            tool_factory=lambda *_: object(),
            logger=FakeLoggerPort(),
            advisor=advisor,
            manager=manager,
            max_advisor_corrections=1,
        )
        context = ReviewExecutionContext(
            repo_path=Path("."),
            changed_files=("src/example.py",),
            model="test-model",
        )
        received_messages: tuple[ConversationMessage, ...] | None = None

        def rerun(
            _: str,
            __: frozenset[str],
            continuation_messages: tuple[ConversationMessage, ...],
        ) -> PhaseResult:
            nonlocal received_messages
            received_messages = continuation_messages
            return PhaseResult(conversation_messages=continuation_messages)

        request = PhaseAdjudicationRequest(
            phase_result=PhaseResult(conversation_messages=initial_messages),
            context=context,
            prompt="original prompt",
            assignment="original assignment",
            rerun=rerun,
        )

        result = PhaseAdjudicator(dependencies).adjudicate(
            ReviewPhase(
                phase_id="engineer",
                phase_name="Engineer Review",
                system_prompt="review",
                role=EngineerAgent(),
            ),
            request,
        )

        assert received_messages is initial_messages
        assert result.conversation_messages is initial_messages
    def test_manager_receives_failed_response_and_advisor_guidance(self) -> None:
        manager = RecordingManager()
        failed_result = PhaseResult(
            llm_reason="peer reason explaining the failed response",
            llm_summary="peer summary of the observed evidence",
        )
        adjudicator, request = self._request(
            SequencedAdvisor(
                [
                    AdvisorDirective(
                        grade=SubAgentGrade.DONT_DO_THIS,
                        feedback="the peer ignored the assigned review boundary",
                        improved_prompt=(
                            "expected response: inspect the complete changeset "
                            "before concluding"
                        ),
                    ),
                    AdvisorDirective(grade=SubAgentGrade.ACCEPTABLE),
                ]
            ),
            manager,
            [PhaseResult(items=["corrected finding"])],
            initial_result=failed_result,
        )

        adjudicator.adjudicate(
            ReviewPhase(
                phase_id="engineer",
                phase_name="Engineer Review",
                system_prompt="review",
                role=EngineerAgent(),
            ),
            request,
        )

        manager_input = manager.calls[0]
        assert "original assignment" in manager_input
        assert "peer reason explaining the failed response" in manager_input
        assert "peer summary of the observed evidence" in manager_input
        assert "don't do this!" in manager_input
        assert "the peer ignored the assigned review boundary" in manager_input
        assert "expected response: inspect the complete changeset" in manager_input

    def test_continuation_prompt_appends_guidance_and_preserves_peer_messages(
        self,
    ) -> None:
        initial_messages = (
            ConversationMessage(role="assistant", content="original peer response"),
            ConversationMessage(role="tool", content="original tool evidence"),
        )
        received_prompt: str | None = None
        received_messages: tuple[ConversationMessage, ...] | None = None

        def rerun(
            prompt: str,
            _: frozenset[str],
            continuation_messages: tuple[ConversationMessage, ...],
        ) -> PhaseResult:
            nonlocal received_prompt, received_messages
            received_prompt = prompt
            received_messages = continuation_messages
            return PhaseResult(conversation_messages=continuation_messages)

        advisor = SequencedAdvisor(
            [
                AdvisorDirective(
                    grade=SubAgentGrade.DONT_DO_THIS,
                    feedback="advisor rationale for restarting the phase",
                    improved_prompt="expected response for the restarted phase",
                ),
                AdvisorDirective(grade=SubAgentGrade.ACCEPTABLE),
            ]
        )
        manager = RecordingManager()
        dependencies = MultiPhaseReviewDependencies(
            command_bus=object(),
            tool_factory=lambda *_: object(),
            logger=FakeLoggerPort(),
            advisor=advisor,
            manager=manager,
            max_advisor_corrections=1,
        )
        context = ReviewExecutionContext(
            repo_path=Path("."),
            changed_files=("src/example.py",),
            model="test-model",
        )
        request = PhaseAdjudicationRequest(
            phase_result=PhaseResult(conversation_messages=initial_messages),
            context=context,
            prompt="original prompt",
            assignment="original assignment",
            rerun=rerun,
        )

        adjudicator = PhaseAdjudicator(dependencies)
        adjudicator.adjudicate(
            ReviewPhase(
                phase_id="engineer",
                phase_name="Engineer Review",
                system_prompt="review",
                role=EngineerAgent(),
            ),
            request,
        )

        assert received_prompt is not None
        assert "original prompt" in received_prompt
        assert "advisor rationale for restarting the phase" in received_prompt
        assert "expected response for the restarted phase" in received_prompt
        assert "simplified assignment" in received_prompt
        assert received_messages == initial_messages
        assert received_messages[0].content == "original peer response"
        assert received_messages[1].content == "original tool evidence"

    def test_raises_after_two_blocking_corrections_with_complete_transcript(
        self,
    ) -> None:
        initial_messages = (
            ConversationMessage(role="assistant", content="initial peer response"),
            ConversationMessage(role="tool", content="initial tool evidence"),
        )
        advisor = RecordingAdvisor(
            [
                AdvisorDirective(
                    grade=SubAgentGrade.DONT_DO_THIS,
                    feedback="first correction",
                ),
                AdvisorDirective(
                    grade=SubAgentGrade.DONT_DO_THIS,
                    feedback="second correction",
                ),
                AdvisorDirective(
                    grade=SubAgentGrade.DONT_DO_THIS,
                    feedback="final blocking assessment",
                ),
            ]
        )
        manager = RecordingManager()
        dependencies = MultiPhaseReviewDependencies(
            command_bus=object(),
            tool_factory=lambda *_: object(),
            logger=FakeLoggerPort(),
            advisor=advisor,
            manager=manager,
            max_advisor_corrections=2,
        )
        context = ReviewExecutionContext(
            repo_path=Path("."),
            changed_files=("src/example.py",),
            model="test-model",
        )
        rerun_messages: list[tuple[ConversationMessage, ...]] = []

        def rerun(
            _: str,
            __: frozenset[str],
            continuation_messages: tuple[ConversationMessage, ...],
        ) -> PhaseResult:
            correction_number = len(rerun_messages) + 1
            rerun_messages.append(continuation_messages)
            return PhaseResult(
                conversation_messages=(
                    *continuation_messages,
                    ConversationMessage(
                        role="assistant",
                        content=f"corrected peer response {correction_number}",
                    ),
                    ConversationMessage(
                        role="tool",
                        content=f"corrected tool evidence {correction_number}",
                    ),
                )
            )

        request = PhaseAdjudicationRequest(
            phase_result=PhaseResult(conversation_messages=initial_messages),
            context=context,
            prompt="original prompt",
            assignment="original assignment",
            rerun=rerun,
        )

        with pytest.raises(ReviewBudgetExhaustedError, match="Engineer Review"):
            PhaseAdjudicator(dependencies).adjudicate(
                ReviewPhase(
                    phase_id="engineer",
                    phase_name="Engineer Review",
                    system_prompt="review",
                    role=EngineerAgent(),
                ),
                request,
            )

        first_correction = (
            *initial_messages,
            ConversationMessage(
                role="assistant",
                content="corrected peer response 1",
            ),
            ConversationMessage(
                role="tool",
                content="corrected tool evidence 1",
            ),
        )
        second_correction = (
            *first_correction,
            ConversationMessage(
                role="assistant",
                content="corrected peer response 2",
            ),
            ConversationMessage(
                role="tool",
                content="corrected tool evidence 2",
            ),
        )
        assert rerun_messages == [initial_messages, first_correction]
        assert advisor.assessed_messages == [
            initial_messages,
            first_correction,
            second_correction,
        ]
        assert len(manager.calls) == 2
