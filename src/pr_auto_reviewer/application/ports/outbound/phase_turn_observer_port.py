"""PhaseTurnObserverPort — the advisor grades each peer turn as it happens."""

from __future__ import annotations

from typing import Protocol

from pr_auto_reviewer.domain.value_objects.advisor_directive import (
    AdvisorDirective,
)
from pr_auto_reviewer.domain.value_objects.advisor_turn_evidence import (
    AdvisorTurnEvidence,
)


class PhaseTurnObserverPort(Protocol):
    """Watch a peer conversation turn-by-turn and interrupt drift early.

    Unlike the post-phase grading in
    ``AssessPhasePort``, this contract observes every raw peer turn
    while the conversation is still running, so a drifting sub-agent is
    corrected mid-flight instead of after its output is complete.
    """

    def observe(
        self,
        peer_content: str | AdvisorTurnEvidence,
        phase_name: str = "",
        review_session: str = "",
        pr_identifier_service: str = "",
        changed_files: list[str] | None = None,
    ) -> AdvisorDirective:
        """Grade one structured peer turn and return its directive."""
        ...
