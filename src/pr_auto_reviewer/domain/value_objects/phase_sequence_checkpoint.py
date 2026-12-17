from dataclasses import dataclass

from pr_auto_reviewer.domain.entities.review_finding import ReviewFinding
from pr_auto_reviewer.domain.value_objects.phase_result import PhaseResult


@dataclass(frozen=True)
class PhaseSequenceCheckpoint:
    phase_name: str
    phase_index: int
    completed_turn: int
    completed_phase_results: tuple[PhaseResult, ...]
    completed_findings: tuple[ReviewFinding, ...]
    next_phase_brief: str | None
    accumulated_praise: tuple[object, ...]
    accumulated_suggestions: tuple[object, ...]
