from pathlib import Path
from unittest.mock import MagicMock

from pr_auto_reviewer.application.services.multi_phase_review_dependencies import (
    MultiPhaseReviewDependencies,
)
from pr_auto_reviewer.application.services.phase_sequence_runner import (
    PhaseSequenceRunner,
)
from pr_auto_reviewer.application.services.phase_sequence_state import (
    PhaseSequenceState,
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
