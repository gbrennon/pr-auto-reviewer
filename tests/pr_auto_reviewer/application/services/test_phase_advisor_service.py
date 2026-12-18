"""Tests for PhaseAdvisorService."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from pr_auto_reviewer.application.dtos.phase_result_payload_codec import (
    PhaseResultPayloadCodec,
)
from pr_auto_reviewer.application.dtos.requests.assess_phase_request import (
    AssessPhaseRequest,
)
from pr_auto_reviewer.application.services.phase_advisor_service import (
    PhaseAdvisorService as PhaseAdvisorFacade,
)
from pr_auto_reviewer.application.services.phase_assessment_service import (
    PhaseAssessmentService,
)
from pr_auto_reviewer.application.services.phase_turn_observer_service import (
    PhaseTurnObserverService,
)
from pr_auto_reviewer.domain.entities.engineer_agent import EngineerAgent
from pr_auto_reviewer.domain.exceptions.llm_response_malformed_error import (
    LlmResponseMalformedError,
)
from pr_auto_reviewer.domain.exceptions.llm_unavailable_error import (
    LlmUnavailableError,
)
from pr_auto_reviewer.domain.value_objects.advisor_directive import (
    AdvisorDirective,
)
from pr_auto_reviewer.domain.value_objects.advisor_turn_evidence import (
    AdvisorTurnEvidence,
)
from pr_auto_reviewer.domain.value_objects.conversation_purpose import (
    ConversationPurpose,
)
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult
from pr_auto_reviewer.domain.value_objects.review_interaction_context import (
    ReviewInteractionContext,
)
from pr_auto_reviewer.domain.value_objects.review_phase import ReviewPhase
from pr_auto_reviewer.domain.value_objects.sub_agent_grade import (
    SubAgentGrade,
)
from pr_auto_reviewer.domain.value_objects.turn_kind import TurnKind
from tests.fakes import (
    FakeContextPromptRenderer,
)
from tests.pr_auto_reviewer.application.services.fake_logger import FakeLoggerPort


def _phase() -> ReviewPhase:
    """A review phase with an engineer peer."""
    return ReviewPhase(
        phase_id="bug-hunt",
        phase_name="Bug Hunt",
        system_prompt="inspect the diff",
        role=EngineerAgent(),
    )


def _phase_result(**overrides) -> PhaseResult:
    values = {
        "items": [],
        "llm_verdict": "approved",
        "llm_reason": "Explicit review reason",
        "llm_summary": "Explicit review summary",
        "llm_suggestions": [],
        "llm_praise": [],
    }
    values.update(overrides)
    return PhaseResult(**values)


def _assess(
    advisor,
    phase: ReviewPhase,
    assignment: str,
    phase_result: PhaseResult,
    review_session: str,
    pr_identifier_service: str = "",
) -> AdvisorDirective:
    """Assess through the domain-rich outbound port contract."""
    return advisor.assess(
        phase,
        assignment,
        phase_result,
        ReviewInteractionContext(
            review_session=review_session,
            pr_identifier_service=pr_identifier_service,
        ),
    )


class TestPhaseAdvisor:
    """The advisor grades a finished phase against its assignment."""

    def test_assess_sends_grade_prompt_and_parses_directive(self) -> None:
        chat = MagicMock()
        chat.send.return_value = (
            '{"grade": "okok", "feedback": "stayed on task", '
            '"improved_prompt": ""}'
        )
        advisor = PhaseAssessmentService(chat_port=chat, prompt_renderer=FakeContextPromptRenderer(), logger=FakeLoggerPort())

        directive = _assess(advisor, _phase(),
        "find bugs in the diff",
        _phase_result(),
        
        review_session="test-session",)

        assert directive.grade is SubAgentGrade.OKOK
        assert directive.feedback == "stayed on task"
        assert directive.blocks_output is False
        assert len(chat.send.call_args_list) == 1
        messages = chat.send.call_args.args[0]
        assert any("impressive" in m.content for m in messages)
        assert chat.send.call_args.kwargs["purpose"] is ConversationPurpose.ADVISOR_PHASE
        assert chat.send.call_args.kwargs["session_id"] == (
            "test-session:phase:Bug Hunt:role:advisor"
        )

    def test_assess_publishes_exchange_with_grade_metadata(self) -> None:
        chat = MagicMock()
        chat.send.return_value = (
            '{"grade": "amazing", "feedback": "grounded progress"}'
        )
        bus = MagicMock()
        advisor = PhaseAssessmentService(chat_port=chat, command_bus=bus, prompt_renderer=FakeContextPromptRenderer(), logger=FakeLoggerPort())

        _assess(advisor, _phase(), "assignment",
        _phase_result(run_snippet_calls=1),
        review_session="test-session",)

        event = bus.dispatch.call_args.args[0]
        assert event.role == "advisor"
        assert event.metadata["grade"] == "amazing"
        assert event.metadata["feedback"] == "grounded progress"
    def test_assess_includes_ordered_tool_actions_in_evidence(self) -> None:
        chat = MagicMock()
        chat.send.return_value = '{"grade": "okok", "feedback": "saw actions"}'
        advisor = PhaseAssessmentService(
            chat_port=chat,
            prompt_renderer=FakeContextPromptRenderer(),
            logger=FakeLoggerPort(),
        )

        _assess(
            advisor,
            _phase(),
            "assignment",
            _phase_result(
                tool_actions=("get_changed_files", "run_git", "read_file"),
            ),
            review_session="test-session",
        )

        user_message = next(
            message
            for message in chat.send.call_args.args[0]
            if "Tool evidence:" in message.content
        )
        assert "get_changed_files, run_git, read_file" in user_message.content
        assert "arguments" not in user_message.content
        assert "secret" not in user_message.content


    def test_observe_publishes_exchange_with_grade_metadata(self) -> None:
        chat = MagicMock()
        chat.send.return_value = '{"grade": "whatever", "feedback": "drifted"}'
        bus = MagicMock()
        advisor = PhaseTurnObserverService(chat_port=chat, command_bus=bus, prompt_renderer=FakeContextPromptRenderer(), logger=FakeLoggerPort())

        advisor.observe(
            AdvisorTurnEvidence(
                phase_name="Bug Hunt — Diff",
                turn_kind=TurnKind.TOOL_CALL,
                tool_name="run_git",
            ),
            review_session="test-session",
        )

        event = bus.dispatch.call_args.args[0]
        assert event.role == "advisor"
        assert event.metadata["grade"] == "whatever"
        assert event.metadata["feedback"] == "drifted"
        assert chat.send.call_args.kwargs["session_id"] == (
            "test-session:phase:Bug Hunt — Diff:role:advisor"
        )

    def test_observe_uses_distinct_budget_session_for_each_phase(self) -> None:
        chat = MagicMock()
        chat.send.return_value = '{"grade": "okok", "feedback": ""}'
        advisor = PhaseTurnObserverService(
            chat_port=chat,
            prompt_renderer=FakeContextPromptRenderer(),
            logger=FakeLoggerPort(),
        )

        for phase_name in ("Bug Hunt — Diff", "Architecture Review"):
            advisor.observe(
                AdvisorTurnEvidence(
                    phase_name=phase_name,
                    turn_kind=TurnKind.TOOL_CALL,
                ),
                review_session="test-session",
            )

        assert [
            call.kwargs["session_id"] for call in chat.send.call_args_list
        ] == [
            "test-session:phase:Bug Hunt — Diff:role:advisor",
            "test-session:phase:Architecture Review:role:advisor",
        ]

    def test_observe_passes_changed_files_in_user_prompt(self) -> None:
        chat = MagicMock()
        chat.send.return_value = '{"grade": "okok", "feedback": ""}'
        advisor = PhaseTurnObserverService(chat_port=chat, prompt_renderer=FakeContextPromptRenderer(), logger=FakeLoggerPort())

        advisor.observe(
            AdvisorTurnEvidence(
                phase_name="Bug Hunt — Diff",
                turn_kind=TurnKind.TOOL_CALL,
                tool_name="read_file",
                tool_path="Cargo.toml",
            ),
            review_session="test-session",
        )

        messages = chat.send.call_args.args[0]
        user_msg = messages[-1]
        assert "Cargo.toml" in user_msg.content
        assert "CHANGELOG.md" not in user_msg.content
        assert "read_file" in user_msg.content

    def test_assess_parses_grade_from_fenced_json(self) -> None:
        chat = MagicMock()
        chat.send.return_value = (
            '```json\n{"grade": "don\'t do this!", "feedback": "off task", '
            '"improved_prompt": "re-explain the task"}\n```'
        )
        advisor = PhaseAssessmentService(chat_port=chat, prompt_renderer=FakeContextPromptRenderer(), logger=FakeLoggerPort())

        directive = _assess(advisor, _phase(), "assignment", _phase_result(),
        
        review_session="test-session",)

        assert directive.grade is SubAgentGrade.DONT_DO_THIS
        assert directive.feedback == "off task"
        assert directive.improved_prompt == "re-explain the task"
        assert directive.blocks_output is True

    def test_assess_unparseable_reply_becomes_blocking_correction(self) -> None:
        chat = MagicMock()
        chat.send.return_value = "the phase was great"
        advisor = PhaseAssessmentService(chat_port=chat, prompt_renderer=FakeContextPromptRenderer(), logger=FakeLoggerPort())

        directive = _assess(advisor, _phase(), "assignment", _phase_result(),
        review_session="test-session",)

        assert directive.grade is SubAgentGrade.DONT_DO_THIS
        assert directive.blocks_output is True

    def test_assess_chat_failure_is_not_silently_accepted(self) -> None:
        chat = MagicMock()
        chat.send.side_effect = RuntimeError("ollama down")
        advisor = PhaseAssessmentService(chat_port=chat, prompt_renderer=FakeContextPromptRenderer(), logger=FakeLoggerPort())

        with pytest.raises(RuntimeError, match="ollama down"):
            _assess(advisor, _phase(), "assignment", _phase_result(),
            review_session="test-session",)


    def test_assess_raises_llm_unavailable_error(self) -> None:
        chat = MagicMock()
        chat.send.side_effect = LlmUnavailableError("host unreachable")
        advisor = PhaseAssessmentService(chat_port=chat, prompt_renderer=FakeContextPromptRenderer(), logger=FakeLoggerPort())

        with pytest.raises(LlmUnavailableError, match="host unreachable"):
            _assess(advisor, _phase(), "assignment", _phase_result(),
                review_session="test-session",)

    def test_observe_raises_llm_unavailable_error(self) -> None:
        chat = MagicMock()
        chat.send.side_effect = LlmUnavailableError("host unreachable")
        advisor = PhaseTurnObserverService(chat_port=chat, prompt_renderer=FakeContextPromptRenderer(), logger=FakeLoggerPort())

        with pytest.raises(LlmUnavailableError, match="host unreachable"):
            advisor.observe(
                AdvisorTurnEvidence(
                    phase_name="Bug Hunt",
                    turn_kind=TurnKind.TOOL_CALL,
                ),
                review_session="test-session",
            )

    def test_assess_prompt_includes_peer_role_contract(self) -> None:
        chat = MagicMock()
        chat.send.return_value = '{"grade": "whatever"}'
        advisor = PhaseAssessmentService(chat_port=chat, prompt_renderer=FakeContextPromptRenderer(), logger=FakeLoggerPort())

        _assess(advisor, _phase(), "find bugs", _phase_result(),
        
        review_session="test-session",)

        messages = chat.send.call_args.args[0]
        user_content = messages[-1].content
        assert "engineer" in user_content
        assert "find bugs" in user_content
        assert "responsibility" in user_content.lower()

    def test_assess_reads_grade_from_the_documented_key(self) -> None:
        chat = MagicMock()
        chat.send.return_value = (
            '{"grade": "whatever", "feedback": "drifted"}'
        )
        advisor = PhaseAssessmentService(chat_port=chat, prompt_renderer=FakeContextPromptRenderer(), logger=FakeLoggerPort())

        directive = _assess(advisor, _phase(), "assignment", _phase_result(),
        review_session="test-session",)

        assert directive.grade is SubAgentGrade.WHATEVER
        assert directive.feedback == "drifted"

    def test_assess_rejects_a_verdict_key_as_a_grade_with_correction(self) -> None:
        chat = MagicMock()
        chat.send.return_value = (
            '{"verdict": "changes_requested", "reason": "found bugs"}'
        )
        advisor = PhaseAssessmentService(chat_port=chat, prompt_renderer=FakeContextPromptRenderer(), logger=FakeLoggerPort())

        directive = _assess(advisor, _phase(), "assignment", _phase_result(),
        review_session="test-session",)

        assert directive.grade is SubAgentGrade.DONT_DO_THIS
        assert directive.blocks_output is True

    def test_observe_rejects_a_verdict_key_as_a_grade(self) -> None:
        chat = MagicMock()
        chat.send.return_value = '{"verdict": "approved"}'
        advisor = PhaseTurnObserverService(chat_port=chat, prompt_renderer=FakeContextPromptRenderer(), logger=FakeLoggerPort())

        with pytest.raises(LlmResponseMalformedError):
            advisor.observe(
                AdvisorTurnEvidence(
                    phase_name="Bug Hunt — Diff",
                    turn_kind=TurnKind.TOOL_CALL,
                ),
                review_session="test-session",
            )

    def test_grade_prompt_carries_tool_evidence_counts(self) -> None:
        chat = MagicMock()
        chat.send.return_value = '{"grade": "okok"}'
        advisor = PhaseAssessmentService(chat_port=chat, prompt_renderer=FakeContextPromptRenderer(), logger=FakeLoggerPort())
        result = _phase_result(
            turn_count=6, read_file_calls=3, run_snippet_calls=1,
        )

        _assess(advisor, _phase(), "find bugs", result,
        review_session="test-session",)

        sent = chat.send.call_args.args[0]
        evidence_lines = [
            m.content for m in sent if "Tool evidence:" in m.content
        ]
        assert len(evidence_lines) == 1
        assert "turns: 6" in evidence_lines[0]
        assert "read_file: 3" in evidence_lines[0]
        assert "run_snippet: 1" in evidence_lines[0]

    def test_impressive_with_zero_snippets_is_capped_to_okok(self) -> None:
        chat = MagicMock()
        chat.send.return_value = '{"grade": "impressive"}'
        bus = MagicMock()
        advisor = PhaseAssessmentService(chat_port=chat, command_bus=bus, prompt_renderer=FakeContextPromptRenderer(), logger=FakeLoggerPort())
        result = _phase_result(turn_count=4)

        directive = _assess(advisor, _phase(), "find bugs", result,
        review_session="test-session",)

        assert directive.grade is SubAgentGrade.OKOK
        event = bus.dispatch.call_args.args[0]
        assert event.metadata["grade"] == "okok"

    def test_impressive_survives_when_a_snippet_ran(self) -> None:
        chat = MagicMock()
        chat.send.return_value = '{"grade": "impressive"}'
        advisor = PhaseAssessmentService(chat_port=chat, prompt_renderer=FakeContextPromptRenderer(), logger=FakeLoggerPort())
        result = _phase_result(turn_count=6, run_snippet_calls=2)

        directive = _assess(advisor, _phase(), "find bugs", result,
        review_session="test-session",)

        assert directive.grade is SubAgentGrade.IMPRESSIVE

    def test_non_top_grades_pass_through_uncapped(self) -> None:
        chat = MagicMock()
        chat.send.return_value = '{"grade": "whatever"}'
        advisor = PhaseAssessmentService(chat_port=chat, prompt_renderer=FakeContextPromptRenderer(), logger=FakeLoggerPort())
        result = _phase_result()

        directive = _assess(advisor, _phase(), "find bugs", result,
        review_session="test-session",)

        assert directive.grade is SubAgentGrade.WHATEVER

    def test_execute_maps_primitive_request_to_response(self) -> None:
        chat = MagicMock()
        chat.send.return_value = (
            '{"grade": "amazing", "feedback": "grounded", '
            '"improved_prompt": "recheck"}'
        )
        assessment = PhaseAssessmentService(
            chat_port=chat,
            prompt_renderer=FakeContextPromptRenderer(),
            logger=FakeLoggerPort(),
        )
        advisor = PhaseAdvisorFacade(assessment_port=assessment)
        phase = _phase()

        response = advisor.execute(AssessPhaseRequest(
            phase_id=phase.phase_id,
            phase_name=phase.phase_name,
            system_prompt=phase.system_prompt,
            role=phase.role.role if phase.role else "",
            assignment="find bugs",
            phase_result=PhaseResultPayloadCodec.to_payload(
                _phase_result(run_snippet_calls=1)
            ),
            review_session="test-session",
        ))

        assert response.grade == "amazing"
        assert response.feedback == "grounded"
        assert response.improved_prompt == "recheck"

    def test_assess_accepts_domain_phase_values(self) -> None:
        chat = MagicMock()
        chat.send.return_value = '{"grade": "okok", "feedback": "grounded"}'
        advisor = PhaseAssessmentService(
            chat_port=chat,
            prompt_renderer=FakeContextPromptRenderer(),
            logger=FakeLoggerPort(),
        )

        from pr_auto_reviewer.domain.value_objects.review_interaction_context import (
            ReviewInteractionContext,
        )

        directive = advisor.assess(
            _phase(),
            "find bugs",
            _phase_result(),
            ReviewInteractionContext(review_session="test-session"),
        )

        assert directive.grade is SubAgentGrade.OKOK
        assert directive.feedback == "grounded"

    def test_chat_failure_logs_exception_details_through_port(self) -> None:
        chat = MagicMock()
        chat.send.side_effect = RuntimeError("ollama down")
        logger = FakeLoggerPort()
        advisor = PhaseAssessmentService(
            chat_port=chat,
            prompt_renderer=FakeContextPromptRenderer(),
            logger=logger,
        )

        with pytest.raises(RuntimeError, match="ollama down"):
            _assess(advisor, _phase(), "assignment", _phase_result(),
                    review_session="test-session")

        assert logger.calls == [
            ("warning", "Advisor grading failed for phase Bug Hunt: ollama down")
        ]
    def test_execute_delegates_to_assessment_port(self) -> None:
        assessment = MagicMock()
        assessment.assess.return_value = AdvisorDirective(
            grade=SubAgentGrade.OKOK,
            feedback="grounded",
        )
        advisor = PhaseAdvisorFacade(assessment_port=assessment)
        phase = _phase()

        response = advisor.execute(AssessPhaseRequest(
            phase_id=phase.phase_id,
            phase_name=phase.phase_name,
            system_prompt=phase.system_prompt,
            role=phase.role.role if phase.role else "",
            assignment="find bugs",
            phase_result=PhaseResultPayloadCodec.to_payload(_phase_result()),
            review_session="test-session",
        ))

        assert response.grade == "okok"
        assert response.feedback == "grounded"
        assessment.assess.assert_called_once()
        assert not hasattr(advisor, "assess")
        assert not hasattr(advisor, "observe")