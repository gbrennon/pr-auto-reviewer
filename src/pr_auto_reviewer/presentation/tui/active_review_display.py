from __future__ import annotations

from pr_auto_reviewer.domain.value_objects.active_review_progress import (
    ActiveReviewProgress,
)


class ActiveReviewDisplay:
    """Format active-review progress consistently across TUI screens."""

    def summary(self, review: ActiveReviewProgress) -> str:
        """Return the compact dashboard summary for an active review."""
        return (
            f"Active [{review.lifecycle_state.upper()}]: {review.repository} · "
            f"PR #{review.pr_number} · {self.phase(review)} · "
            f"turn {self.turn(review)} · "
            f"{self._value_or(review.activity_message, 'working')}"
        )

    def details(self, review: ActiveReviewProgress) -> str:
        """Return the detailed active-review panel text."""
        latest_action = self.action(review)
        return (
            f"Repository: {review.repository}\n"
            f"Pull request: #{review.pr_number} {review.pr_title}\n"
            f"Head SHA: {review.head_sha}\n"
            f"Started: {review.started_at}\n"
            f"Lifecycle: {review.lifecycle_state.upper()}\n"
            f"Activity: {self._value_or(review.activity_message, 'No current activity')}\n"
            f"Phase: {self.phase(review)}\n"
            f"Agent: {self._value_or(review.subagent_role, 'Not assigned')}\n"
            f"Turn: {self.turn(review)}\n"
            f"Latest action: {latest_action}"
        )

    def phase(self, review: ActiveReviewProgress) -> str:
        """Return a clear phase label with progress when available."""
        name = self._value_or(review.phase_name, "Initializing")
        if review.total_phases <= 0:
            return name
        return f"{name} ({review.phase_index}/{review.total_phases})"

    def turn(self, review: ActiveReviewProgress) -> str:
        """Return turn progress or an explicit pre-turn label."""
        if review.max_turns <= 0:
            return "Not started"
        return f"{review.current_turn}/{review.max_turns}"

    def action(self, review: ActiveReviewProgress) -> str:
        """Return the latest tool action or an explicit waiting label."""
        tool_call = self._value_or(review.last_tool_call, "")
        if not tool_call:
            return "Waiting for first action"
        if not review.last_tool_args:
            return tool_call
        return f"{tool_call} {review.last_tool_args}"

    @staticmethod
    def _value_or(value: str, fallback: str) -> str:
        return fallback if value.casefold() == "starting" or not value else value
