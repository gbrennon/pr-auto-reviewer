"""ConversationPromptRendererAdapter contract — renders representative prompts."""

from __future__ import annotations

import pytest

from pr_auto_reviewer.domain.entities.advisor_agent import AdvisorAgent
from pr_auto_reviewer.domain.entities.manager_agent import ManagerAgent
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.conversation_prompt import (
    ConversationPrompt,
)
from pr_auto_reviewer.infrastructure.container.conversation_prompt_renderer_adapter import (
    ConversationPromptRendererAdapter,
)


class TestConversationPromptRendererAdapter:
    """Behaviour of the infrastructure adapter mapping prompt kinds to renderers."""

    @pytest.fixture
    def adapter(self) -> ConversationPromptRendererAdapter:
        return ConversationPromptRendererAdapter()

    @pytest.mark.parametrize(
        "prompt,context",
        [
            (ConversationPrompt.INITIAL_USER, {"file_listing": "- a.py", "repo_path": "/repo", "exploration_budget": "(0, 10)"}),
            (ConversationPrompt.VERIFY_INITIAL_USER, {"repo_path": "/repo", "audit": "audit"}),
            (ConversationPrompt.VERIFY_EMPTY_USER, {"audit": "audit"}),
            (ConversationPrompt.VERIFY_UNPARSEABLE_USER, {"audit": "audit"}),
            (ConversationPrompt.EMPTY_USER, {}),
            (ConversationPrompt.UNPARSEABLE_USER, {}),
            (ConversationPrompt.PHASE, {"feedback": "fb", "assignment": "as", "role_brief": "rb", "methodology": "meth", "system_prompt": "sp"}),
            (ConversationPrompt.FEEDBACK, {"round_number": 1, "escalation": "ex", "previous_verdict": "APPROVED", "previous_explanation": "exp", "attempts": [], "reported_count": 0, "invalid_count": 0, "refuted_count": 0, "coverage_gap_count": 0, "accepted_count": 0}),
            (ConversationPrompt.ADVISOR_CORRECTION, {"phase_prompt": "pp", "correction": "corr", "manager_replan": "mr"}),
            (ConversationPrompt.ADVISOR_BLOCK, {"feedback": "fb"}),
            (ConversationPrompt.ADVISOR_FEEDBACK, {"feedback": "fb"}),
            (ConversationPrompt.REPEATED_TOOL_CALL, {}),
            (ConversationPrompt.FORCE_VERDICT, {}),
            (ConversationPrompt.EXPLORE_BEFORE_VERDICT, {}),
            (ConversationPrompt.SUGGESTIONS_PRAISE, {}),
            (ConversationPrompt.ISSUE_CONTENT_SYSTEM, {}),
            (ConversationPrompt.ISSUE_CONTENT_USER, {"description": "d", "file_path": "f.py", "category": "bug", "severity": "major", "pr_identifier": "1"}),
            (ConversationPrompt.ADVISOR_TURN_GRADE_SYSTEM, {"advisor": AdvisorAgent()}),
            (ConversationPrompt.ADVISOR_TURN_GRADE_USER, {"phase_name": "p", "turn_kind": "t", "tool_name": "n", "tool_path": "p.py", "claim_count": 1}),
            (ConversationPrompt.ADVISOR_PHASE_GRADE_SYSTEM, {"advisor": AdvisorAgent()}),
            (ConversationPrompt.ADVISOR_PHASE_GRADE_USER, {"assigned_task": "t", "phase_name": "p", "phase_verdict": "v", "phase_reason": "r", "findings": "f", "tool_evidence": "e"}),
            (ConversationPrompt.MANAGER_BRIEF_SYSTEM, {"manager": ManagerAgent()}),
            (ConversationPrompt.MANAGER_BRIEF_USER, {"role_text": "rt", "phase_name": "p", "phase_instructions": "pi", "findings_summary": "fs"}),
        ],
    )
    def test_renders_every_registered_prompt(
        self,
        adapter: ConversationPromptRendererAdapter,
        prompt: ConversationPrompt,
        context: dict[str, object],
    ) -> None:
        result = adapter.render(prompt, context)
        assert isinstance(result, ConversationMessage)
        assert isinstance(result.content, str)
        assert len(result.content) > 0

    def test_unsupported_prompt_raises(
        self,
        adapter: ConversationPromptRendererAdapter,
    ) -> None:
        from typing import cast

        with pytest.raises(ValueError, match="Unsupported conversation prompt"):
            adapter.render(cast(ConversationPrompt, "not_a_valid_prompt"), {})
