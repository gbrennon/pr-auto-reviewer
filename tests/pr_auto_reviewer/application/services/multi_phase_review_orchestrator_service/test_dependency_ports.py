"""Regression tests for orchestration collaborator direction."""

from __future__ import annotations

from typing import get_args, get_type_hints

from pr_auto_reviewer.application.ports.outbound.next_phase_briefing_port import (
    NextPhaseBriefingPort,
)
from pr_auto_reviewer.application.ports.outbound.phase_assessment_port import (
    PhaseAssessmentPort,
)
from pr_auto_reviewer.application.services.multi_phase_review_dependencies import (
    MultiPhaseReviewDependencies,
)


def test_phase_dependencies_use_outbound_collaborator_ports() -> None:
    hints = get_type_hints(MultiPhaseReviewDependencies)

    assert PhaseAssessmentPort in get_args(hints["advisor"])
    assert NextPhaseBriefingPort in get_args(hints["manager"])
