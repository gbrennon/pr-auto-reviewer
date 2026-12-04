from __future__ import annotations

import inspect

from pr_auto_reviewer.application.services.agent_conversation_service import (
    AgentConversationService,
)
from pr_auto_reviewer.application.services.finding_verifier_service import (
    FindingVerifierService,
)


def _public_methods(service_type: type[object]) -> set[str]:
    return {
        name
        for name, _ in inspect.getmembers(service_type, inspect.isfunction)
        if not name.startswith("_")
    }


def test_agent_conversation_service_exposes_only_execute() -> None:
    assert _public_methods(AgentConversationService) == {"execute"}


def test_finding_verifier_service_exposes_only_execute() -> None:
    assert _public_methods(FindingVerifierService) == {"execute"}
