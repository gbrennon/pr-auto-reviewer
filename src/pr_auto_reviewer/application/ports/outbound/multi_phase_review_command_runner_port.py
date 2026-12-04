"""Internal runner seam for multi-phase review commands."""

from typing import Protocol

from pr_auto_reviewer.domain.messages.commands.run_multi_phase_review_command import (
    RunMultiPhaseReviewCommand,
)
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview


class MultiPhaseReviewCommandRunnerPort(Protocol):
    """Run a domain command without crossing the primitive inbound boundary."""

    def run(self, command: RunMultiPhaseReviewCommand) -> CodeReview:
        """Execute the unchanged domain command."""
        ...
