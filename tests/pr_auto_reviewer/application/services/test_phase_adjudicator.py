from pathlib import Path

from pr_auto_reviewer.application.services.multi_phase_review_dependencies import (
    MultiPhaseReviewDependencies,
)
from pr_auto_reviewer.application.services.phase_adjudication_request import (
    PhaseAdjudicationRequest,
)
from pr_auto_reviewer.application.services.phase_adjudicator import PhaseAdjudicator
from pr_auto_reviewer.application.services.phase_assessment_service import (
    PhaseAssessmentService,
)
from pr_auto_reviewer.domain.entities.engineer_agent import EngineerAgent
from pr_auto_reviewer.domain.value_objects.advisor_directive import AdvisorDirective
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.review_execution_context import (
    ReviewExecutionContext,
)
from pr_auto_reviewer.domain.value_objects.review_phase import ReviewPhase
from pr_auto_reviewer.domain.value_objects.sub_agent_grade import SubAgentGrade
from tests.fakes import FakeContextPromptRenderer
from tests.pr_auto_reviewer.application.services.fake_logger import FakeLoggerPort


class SequencedAdvisor:
    def __init__(self, directives: list[AdvisorDirective]) -> None:
        self._directives = iter(directives)

    def assess(self, **_: object) -> AdvisorDirective:
        return next(self._directives)


class RecordingManager:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def brief(self, *, findings_summary: str, **_: object) -> str:
        self.calls.append(findings_summary)
        return "simplified assignment"


class EvidenceAwareAdvisorChat:
    def __init__(self) -> None:
        self.prompts: list[str] = []

    def send(self, messages: list[object], **_: object) -> str:
        prompt = messages[-1].content
        self.prompts.append(prompt)
        required = ("get_changed_files", "run_git", "read_file")
        if all(action in prompt for action in required):
            return '{"grade": "acceptable", "feedback": "all required tools are evidenced"}'
        return '{"grade": "dont_do_this", "feedback": "missing required tools"}'


class TestPhaseAdjudicator:
    def _request(
        self,
        advisor: SequencedAdvisor,
        manager: RecordingManager,
        results: list[PhaseResult],
        max_retries: int = 3,
    ) -> tuple[PhaseAdjudicator, PhaseAdjudicationRequest]:
        dependencies = MultiPhaseReviewDependencies(
            command_bus=object(),
            tool_factory=lambda *_: object(),
            logger=FakeLoggerPort(),
            advisor=advisor,
            manager=manager,
            max_retries=max_retries,
        )
        context = ReviewExecutionContext(
            repo_path=Path("."),
            changed_files=("src/example.py",),
            model="test-model",
        )
        rerun_results = iter(results)

        def rerun(_: str, __: frozenset[str]) -> PhaseResult:
            return next(rerun_results)

        request = PhaseAdjudicationRequest(
            phase_result=PhaseResult(),
            context=context,
            prompt="original prompt",
            assignment="original assignment",
            rerun=rerun,
        )
        return PhaseAdjudicator(dependencies), request

    def test_action_evidence_prevents_false_missing_tool_correction(self) -> None:
        chat = EvidenceAwareAdvisorChat()
        advisor = PhaseAssessmentService(
            chat_port=chat,
            prompt_renderer=FakeContextPromptRenderer(),
            logger=FakeLoggerPort(),
        )
        dependencies = MultiPhaseReviewDependencies(
            command_bus=object(),
            tool_factory=lambda *_: object(),
            logger=FakeLoggerPort(),
            advisor=advisor,
        )
        phase_result = PhaseResult(
            tool_actions=("get_changed_files", "run_git", "read_file"),
        )
        rerun_calls: list[str] = []
        request = PhaseAdjudicationRequest(
            phase_result=phase_result,
            context=ReviewExecutionContext(
                repo_path=Path("."),
                changed_files=("src/example.py",),
                model="test-model",
                review_session="test-session",
            ),
            prompt="inspect the diff",
            assignment="find bugs",
            rerun=lambda prompt, _: (rerun_calls.append(prompt) or PhaseResult()),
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

        assert result == phase_result
        assert rerun_calls == []
        assert all(
            action in chat.prompts[0]
            for action in ("get_changed_files", "run_git", "read_file")
        )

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

    def test_continues_after_bounded_bad_grades(self) -> None:
        manager = RecordingManager()
        adjudicator, request = self._request(
            SequencedAdvisor(
                [
                    AdvisorDirective(grade=SubAgentGrade.DONT_DO_THIS),
                    AdvisorDirective(grade=SubAgentGrade.WHATEVER),
                ]
            ),
            manager,
            [PhaseResult(), PhaseResult()],
            max_retries=2,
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

        assert result.items == []
        assert len(manager.calls) == 2
