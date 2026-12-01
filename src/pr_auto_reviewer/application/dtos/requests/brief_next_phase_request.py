"""Primitive input data for briefing the next review phase."""

from dataclasses import dataclass


@dataclass(frozen=True)
class BriefNextPhaseRequest:
    """Identify the upcoming phase without carrying domain objects."""

    phase_id: str
    phase_name: str
    system_prompt: str
    role: str
    findings_summary: str
    review_session: str
    pr_identifier_service: str = ""
