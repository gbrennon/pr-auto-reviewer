"""Primitive input data for assessing a completed review phase."""

from dataclasses import dataclass, field

from pr_auto_reviewer.application.dtos.primitive_json import JsonObject


@dataclass(frozen=True)
class AssessPhaseRequest:
    """Identify a phase and carry its result without domain objects."""

    phase_id: str
    phase_name: str
    system_prompt: str
    role: str
    assignment: str
    phase_result: JsonObject = field(default_factory=dict)
    review_session: str = ""
    pr_identifier_service: str = ""
