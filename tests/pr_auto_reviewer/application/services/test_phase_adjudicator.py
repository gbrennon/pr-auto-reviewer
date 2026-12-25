from pathlib import Path

from pr_auto_reviewer.application.services.multi_phase_review_dependencies import (
    MultiPhaseReviewDependencies,
)
from pr_auto_reviewer.application.services.phase_adjudication_request import (
    PhaseAdjudicationRequest,
)
from pr_auto_reviewer.application.services.phase_adjudicator import PhaseAdjudicator
from pr_auto_reviewer.domain.entities.engineer_agent import EngineerAgent
from pr_auto_reviewer.domain.value_objects.advisor_directive import AdvisorDirective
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

    def assess(self, **_: object) -> AdvisorDirective:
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
        advisor: SequencedAdvisor,
        manager: RecordingManager,
        results: list[PhaseResult | Exception],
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
            result = next(rerun_results)
            if isinstance(result, Exception):
                raise result
            return result

        request = PhaseAdjudicationRequest(
            phase_result=PhaseResult(),
            context=context,
            prompt="original prompt",
            assignment="original assignment",
            rerun=rerun,
        )
        return PhaseAdjudicator(dependencies), request

    def test_retries_d_grade_with_advisor_correction(self) -> None:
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
        assert manager.calls == []

    def test_improved_prompt_skips_redundant_manager_replan(self) -> None:
        manager = RecordingManager()
        adjudicator, request = self._request(
            SequencedAdvisor(
                [
                    AdvisorDirective(
                        grade=SubAgentGrade.DONT_DO_THIS,
                        feedback="read the high-risk files first",
                        improved_prompt="Read the control and parser files first.",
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
        assert manager.calls == []

    def test_peer_recovers_after_bounded_advisor_blocks(self) -> None:
        manager = RecordingManager()
        adjudicator, request = self._request(
            SequencedAdvisor(
                [
                    AdvisorDirective(grade=SubAgentGrade.DONT_DO_THIS),
                    AdvisorDirective(
                        grade=SubAgentGrade.WHATEVER,
                        feedback="simplify the evidence gathering",
                    ),
                ]
            ),
            manager,
            [
                PhaseResult(llm_summary="advisor corrected finding"),
                PhaseResult(llm_summary="peer recovered finding"),
            ],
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

        assert result.llm_summary == "peer recovered finding"
        assert len(manager.calls) == 1
        assert "simplify the evidence gathering" in manager.calls[0]

    def test_falls_back_to_latest_phase_result_when_peer_recovery_fails(self) -> None:
        manager = RecordingManager()
        adjudicator, request = self._request(
            SequencedAdvisor(
                [
                    AdvisorDirective(grade=SubAgentGrade.DONT_DO_THIS),
                    AdvisorDirective(grade=SubAgentGrade.WHATEVER),
                ]
            ),
            manager,
            [
                PhaseResult(llm_summary="latest phase finding"),
                RuntimeError("peer rerun failed"),
            ],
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

        assert result.llm_summary == "latest phase finding"
        assert len(manager.calls) == 1
