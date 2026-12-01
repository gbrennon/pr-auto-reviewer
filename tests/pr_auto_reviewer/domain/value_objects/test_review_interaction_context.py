from dataclasses import replace

from pr_auto_reviewer.domain.value_objects.review_interaction_context import (
    ReviewInteractionContext,
)




class TestReviewInteractionContext:
    def test_defaults_are_empty(self) -> None:
        assert ReviewInteractionContext() == ReviewInteractionContext("", "")

    def test_preserves_review_session_and_pr_identifier(self) -> None:
        context = ReviewInteractionContext("session-1", "forgejo:owner/repo#1")

        assert context.review_session == "session-1"
        assert context.pr_identifier_service == "forgejo:owner/repo#1"

    def test_replace_creates_updated_context_without_mutating_original(self) -> None:
        context = ReviewInteractionContext("session-1", "pr-1")

        updated = replace(context, review_session="session-2")

        assert context.review_session == "session-1"
        assert updated.review_session == "session-2"
