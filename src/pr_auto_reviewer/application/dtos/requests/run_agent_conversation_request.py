"""Primitive input data for one agent conversation."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RunAgentConversationRequest:
    """Describe a conversation without carrying infrastructure objects."""

    system_prompt: str
    repo_path: str
    changed_files: tuple[str, ...]
    review_session: str
    model: str = ""
    phase_name: str = ""
    purpose: str = "reviewer_phase"
    existing_item_ids: tuple[str, ...] = ()
    coverage_files: tuple[str, ...] | None = None
