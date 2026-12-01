"""ConversationPromptRendererAdapter — infrastructure adapter for rendering conversation messages."""

from __future__ import annotations

from collections.abc import Mapping

from pr_auto_reviewer.application.ports.outbound.conversation_prompt_renderer_port import (
    ConversationPromptRendererPort,
)
from pr_auto_reviewer.domain.value_objects.conversation_message import (
    ConversationMessage,
)
from pr_auto_reviewer.domain.value_objects.conversation_prompt import (
    ConversationPrompt,
)
from pr_auto_reviewer.infrastructure.templates.conversation_renderers import (
    AdvisorBlockMessageRenderer,
    AdvisorCorrectionRenderer,
    AdvisorFeedbackMessageRenderer,
    AdvisorPhaseGradeSystemRenderer,
    AdvisorPhaseGradeUserRenderer,
    AdvisorTurnGradeSystemRenderer,
    AdvisorTurnGradeUserRenderer,
    EmptyResponseMessageRenderer,
    ExploreBeforeResultsRenderer,
    ExploreBeforeVerdictMessageRenderer,
    FeedbackContextRenderer,
    ForceVerdictMessageRenderer,
    InitialUserMessageRenderer,
    IssueContentSystemRenderer,
    IssueContentUserRenderer,
    ManagerBriefSystemRenderer,
    ManagerBriefUserRenderer,
    PhasePromptRenderer,
    RepeatedToolCallMessageRenderer,
    SuggestionsPraiseMessageRenderer,
    UnparseableResponseMessageRenderer,
    VerifyEmptyResponseRenderer,
    VerifyInitialUserRenderer,
    VerifyUnparseableResponseRenderer,
)
from pr_auto_reviewer.infrastructure.templates.renderer import BaseMessageRenderer


class ConversationPromptRendererAdapter(ConversationPromptRendererPort):
    """Adapt all concrete conversation renderers to the application Protocol."""

    def __init__(self) -> None:
        self._renderers: dict[ConversationPrompt, BaseMessageRenderer] = {
            ConversationPrompt.INITIAL_USER: InitialUserMessageRenderer(),
            ConversationPrompt.EMPTY_USER: EmptyResponseMessageRenderer(),
            ConversationPrompt.UNPARSEABLE_USER: UnparseableResponseMessageRenderer(),
            ConversationPrompt.ADVISOR_BLOCK: AdvisorBlockMessageRenderer(),
            ConversationPrompt.ADVISOR_FEEDBACK: AdvisorFeedbackMessageRenderer(),
            ConversationPrompt.REPEATED_TOOL_CALL: RepeatedToolCallMessageRenderer(),
            ConversationPrompt.FORCE_VERDICT: ForceVerdictMessageRenderer(),
            ConversationPrompt.EXPLORE_BEFORE_VERDICT: ExploreBeforeVerdictMessageRenderer(),
            ConversationPrompt.SUGGESTIONS_PRAISE: SuggestionsPraiseMessageRenderer(),
            ConversationPrompt.VERIFY_INITIAL_USER: VerifyInitialUserRenderer(),
            ConversationPrompt.VERIFY_EMPTY_USER: VerifyEmptyResponseRenderer(),
            ConversationPrompt.VERIFY_UNPARSEABLE_USER: VerifyUnparseableResponseRenderer(),
            ConversationPrompt.EXPLORE_BEFORE_RESULTS: ExploreBeforeResultsRenderer(),
            ConversationPrompt.ISSUE_CONTENT_SYSTEM: IssueContentSystemRenderer(),
            ConversationPrompt.ISSUE_CONTENT_USER: IssueContentUserRenderer(),
            ConversationPrompt.ADVISOR_TURN_GRADE_SYSTEM: AdvisorTurnGradeSystemRenderer(),
            ConversationPrompt.ADVISOR_TURN_GRADE_USER: AdvisorTurnGradeUserRenderer(),
            ConversationPrompt.ADVISOR_PHASE_GRADE_SYSTEM: AdvisorPhaseGradeSystemRenderer(),
            ConversationPrompt.ADVISOR_PHASE_GRADE_USER: AdvisorPhaseGradeUserRenderer(),
            ConversationPrompt.MANAGER_BRIEF_SYSTEM: ManagerBriefSystemRenderer(),
            ConversationPrompt.MANAGER_BRIEF_USER: ManagerBriefUserRenderer(),
            ConversationPrompt.PHASE: PhasePromptRenderer(),
            ConversationPrompt.FEEDBACK: FeedbackContextRenderer(),
            ConversationPrompt.ADVISOR_CORRECTION: AdvisorCorrectionRenderer(),
        }

    def render(
        self,
        prompt: ConversationPrompt,
        context: Mapping[str, object],
    ) -> ConversationMessage:
        """Render one conversation-message template."""
        renderer = self._renderers.get(prompt)
        if renderer is None:
            raise ValueError(f"Unsupported conversation prompt: {prompt}")
        return renderer.render(**dict(context))
