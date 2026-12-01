"""ConversationPrompt — enumerates every conversation-message template kind."""

from __future__ import annotations

from enum import Enum


class ConversationPrompt(str, Enum):
    """Each member names a single rendered conversation-message template.

    The kind is the application-layer contract; infrastructure adapters
    map each kind to its concrete renderer class.  Application services
    never reference a concrete renderer directly.
    """

    INITIAL_USER = "initial_user"
    EMPTY_USER = "empty_user"
    UNPARSEABLE_USER = "unparseable_user"
    ADVISOR_BLOCK = "advisor_block"
    ADVISOR_FEEDBACK = "advisor_feedback"
    REPEATED_TOOL_CALL = "repeated_tool_call"
    FORCE_VERDICT = "force_verdict"
    EXPLORE_BEFORE_VERDICT = "explore_before_verdict"
    SUGGESTIONS_PRAISE = "suggestions_praise"
    VERIFY_INITIAL_USER = "verify_initial_user"
    VERIFY_EMPTY_USER = "verify_empty_user"
    VERIFY_UNPARSEABLE_USER = "verify_unparseable_user"
    EXPLORE_BEFORE_RESULTS = "explore_before_results"
    ISSUE_CONTENT_SYSTEM = "issue_content_system"
    ISSUE_CONTENT_USER = "issue_content_user"
    ADVISOR_TURN_GRADE_SYSTEM = "advisor_turn_grade_system"
    ADVISOR_TURN_GRADE_USER = "advisor_turn_grade_user"
    ADVISOR_PHASE_GRADE_SYSTEM = "advisor_phase_grade_system"
    ADVISOR_PHASE_GRADE_USER = "advisor_phase_grade_user"
    MANAGER_BRIEF_SYSTEM = "manager_brief_system"
    MANAGER_BRIEF_USER = "manager_brief_user"
    PHASE = "phase"
    FEEDBACK = "feedback"
    ADVISOR_CORRECTION = "advisor_correction"
