"""Tests for PhaseManagerService."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from pr_auto_reviewer.application.dtos.requests.brief_next_phase_request import (
    BriefNextPhaseRequest,
)
from pr_auto_reviewer.application.services.next_phase_briefing_service import (
    NextPhaseBriefingService,
)
from pr_auto_reviewer.application.services.phase_manager_service import (
    PhaseManagerService as PhaseManagerFacade,
)
from pr_auto_reviewer.domain.entities.architect_agent import ArchitectAgent
from pr_auto_reviewer.domain.exceptions.llm_response_malformed_error import (
    LlmResponseMalformedError,
)
from pr_auto_reviewer.domain.exceptions.llm_unavailable_error import (
    LlmUnavailableError,
)
from pr_auto_reviewer.domain.value_objects.review_interaction_context import (
    ReviewInteractionContext,
)
from pr_auto_reviewer.domain.value_objects.review_phase import ReviewPhase
from tests.fakes import (
    FakeContextPromptRenderer,
)
from tests.pr_auto_reviewer.application.services.fake_logger import FakeLoggerPort


def _brief(
    manager,
    next_phase: ReviewPhase,
    findings_summary: str,
    review_session: str,
    pr_identifier_service: str = "",
) -> str:
    """Brief through the domain-rich outbound port contract."""
    return manager.brief(
        next_phase,
        findings_summary,
        ReviewInteractionContext(
            review_session=review_session,
            pr_identifier_service=pr_identifier_service,
        ),
    )


class TestPhaseManager:
    """The manager briefs the next phase with a focused task."""

    def test_brief_returns_manager_reply(self) -> None:
        chat = MagicMock()
        chat.send.return_value = "assign the architecture review to the architect"
        manager = NextPhaseBriefingService(chat_port=chat, prompt_renderer=FakeContextPromptRenderer(), logger=FakeLoggerPort())

        brief = _brief(manager, ReviewPhase(
            phase_id="architect",
            phase_name="Architecture Review",
            system_prompt="AAP",
            role=ArchitectAgent(),
        ),
        "found bugs in src/a.py",
        
        review_session="test-session",)

        assert brief == "assign the architecture review to the architect"
        assert len(chat.send.call_args_list) == 1
        messages = chat.send.call_args.args[0]
        assert any("architect" in m.content for m in messages)
        assert any("src/a.py" in m.content for m in messages)
        assert chat.send.call_args.kwargs["session_id"] == (
            "test-session:phase:Architecture Review:role:manager"
        )

    def test_brief_empty_reply_raises_malformed_error(self) -> None:
        chat = MagicMock()
        chat.send.return_value = "   "
        manager = NextPhaseBriefingService(chat_port=chat, prompt_renderer=FakeContextPromptRenderer(), logger=FakeLoggerPort())

        with pytest.raises(LlmResponseMalformedError):
            _brief(manager, ReviewPhase(phase_id="x", phase_name="X", system_prompt=""),
            "",
            review_session="test-session",)

    def test_brief_chat_failure_is_not_silently_accepted(self) -> None:
        chat = MagicMock()
        chat.send.side_effect = RuntimeError("parse error")
        manager = NextPhaseBriefingService(chat_port=chat, prompt_renderer=FakeContextPromptRenderer(), logger=FakeLoggerPort())

        with pytest.raises(RuntimeError, match="parse error"):
            _brief(manager, ReviewPhase(phase_id="x", phase_name="X", system_prompt=""),
            "findings",
            review_session="test-session",)

    def test_brief_raises_llm_unavailable_error(self) -> None:
        chat = MagicMock()
        chat.send.side_effect = LlmUnavailableError("host unreachable")
        manager = NextPhaseBriefingService(chat_port=chat, prompt_renderer=FakeContextPromptRenderer(), logger=FakeLoggerPort())

        with pytest.raises(LlmUnavailableError, match="host unreachable"):
            _brief(manager, ReviewPhase(phase_id="x", phase_name="X", system_prompt=""),
            "findings",
            review_session="test-session",)

    def test_brief_prompt_grounds_in_prior_findings(self) -> None:
        chat = MagicMock()
        chat.send.return_value = "task"
        manager = NextPhaseBriefingService(chat_port=chat, prompt_renderer=FakeContextPromptRenderer(), logger=FakeLoggerPort())

        _brief(manager, ReviewPhase(
            phase_id="architect", phase_name="Architecture Review",
            system_prompt="AAP", role=ArchitectAgent(),
        ),
        "found bugs in src/a.py\nfound leak in src/b.py",
        
        review_session="test-session",)

        messages = chat.send.call_args.args[0]
        user_content = messages[-1].content
        assert "Architecture Review" in user_content
        assert "found bugs in src/a.py" in user_content
        assert "found leak in src/b.py" in user_content

    def test_brief_passes_untruncated_phase_instructions(self) -> None:
        chat = MagicMock()
        chat.send.return_value = "focused task"
        manager = NextPhaseBriefingService(chat_port=chat, prompt_renderer=FakeContextPromptRenderer(), logger=FakeLoggerPort())
        long_instructions = "Scope details " * 40 + "END_OF_INSTRUCTIONS"

        _brief(manager, ReviewPhase(
            phase_id="diff_phase",
            phase_name="Bug Hunt — Diff",
            system_prompt=long_instructions,
            role=ArchitectAgent(),
        ),
        "",
        review_session="test-session",)

        messages = chat.send.call_args.args[0]
        user_content = messages[-1].content
        assert "END_OF_INSTRUCTIONS" in user_content

    def test_execute_maps_primitive_request_to_response(self) -> None:
        chat = MagicMock()
        chat.send.return_value = "assign the architecture review"
        briefing = NextPhaseBriefingService(
            chat_port=chat,
            prompt_renderer=FakeContextPromptRenderer(),
            logger=FakeLoggerPort(),
        )
        manager = PhaseManagerFacade(briefing_port=briefing)
        response = manager.execute(BriefNextPhaseRequest(
            phase_id="architect",
            phase_name="Architecture Review",
            system_prompt="inspect architecture",
            role="architect",
            findings_summary="found a coupling issue",
            review_session="test-session",
            pr_identifier_service="repo#1",
        ))

        assert response.assignment == "assign the architecture review"
    def test_brief_accepts_domain_phase_values(self) -> None:
        chat = MagicMock()
        chat.send.return_value = "assign the architecture review"
        manager = NextPhaseBriefingService(
            chat_port=chat,
            prompt_renderer=FakeContextPromptRenderer(),
            logger=FakeLoggerPort(),
        )

        from pr_auto_reviewer.domain.value_objects.review_interaction_context import (
            ReviewInteractionContext,
        )

        assignment = manager.brief(
            ReviewPhase(
                phase_id="architect",
                phase_name="Architecture Review",
                system_prompt="inspect architecture",
                role=ArchitectAgent(),
            ),
            "found a coupling issue",
            ReviewInteractionContext(
                review_session="test-session",
                pr_identifier_service="repo#1",
            ),
        )

        assert assignment == "assign the architecture review"

    def test_grounding_warning_uses_logger_port(self) -> None:
        chat = MagicMock()
        chat.send.return_value = "Use InventedClass for this phase."
        logger = FakeLoggerPort()
        manager = NextPhaseBriefingService(
            chat_port=chat,
            prompt_renderer=FakeContextPromptRenderer(),
            logger=logger,
        )

        _brief(
            manager,
            ReviewPhase(
                phase_id="architect",
                phase_name="Architecture Review",
                system_prompt="AAP",
                role=ArchitectAgent(),
            ),
            "findings",
            review_session="test-session",
        )

        assert (
            "warning",
            ("Manager brief for phase Architecture Review cited unevidenced "
            "identifiers; genericized before use"),
        ) in logger.calls
        assert (
            "info",
            "Manager briefed phase Architecture Review between phases",
        ) in logger.calls
    def test_execute_delegates_to_briefing_port(self) -> None:
        briefing = MagicMock()
        briefing.brief.return_value = "focused assignment"
        manager = PhaseManagerFacade(briefing_port=briefing)

        response = manager.execute(BriefNextPhaseRequest(
            phase_id="architect",
            phase_name="Architecture Review",
            system_prompt="inspect architecture",
            role="architect",
            findings_summary="found a coupling issue",
            review_session="test-session",
        ))

        assert response.assignment == "focused assignment"
        briefing.brief.assert_called_once()
        assert not hasattr(manager, "brief")