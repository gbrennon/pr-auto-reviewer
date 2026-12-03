from inspect import isfunction

from pr_auto_reviewer.application.services.multi_phase_review_orchestrator_service import (
    MultiPhaseReviewOrchestratorService,
)


def test_inbound_service_exposes_only_execute() -> None:
    public_operations = {
        name
        for name in dir(MultiPhaseReviewOrchestratorService)
        if not name.startswith("_")
        and isfunction(getattr(MultiPhaseReviewOrchestratorService, name))
    }

    assert public_operations == {"execute"}
