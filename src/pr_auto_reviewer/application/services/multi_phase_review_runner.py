"""Run domain multi-phase review commands."""

from __future__ import annotations

from pr_auto_reviewer.application.ports.outbound.multi_phase_review_command_runner_port import (
    MultiPhaseReviewCommandRunnerPort,
)
from pr_auto_reviewer.application.services.multi_phase_review_dependencies import (
    MultiPhaseReviewDependencies,
)
from pr_auto_reviewer.application.services.phase_sequence_runner import (
    PhaseSequenceRunner,
)
from pr_auto_reviewer.application.services.review_attempt_runner import (
    ReviewAttemptRunner,
)
from pr_auto_reviewer.domain.messages.commands.run_multi_phase_review_command import (
    RunMultiPhaseReviewCommand,
)
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview


class MultiPhaseReviewRunner(MultiPhaseReviewCommandRunnerPort):
    """Reset review state and run the configured phase orchestration."""

    def __init__(self, dependencies: MultiPhaseReviewDependencies) -> None:
        self._dependencies = dependencies
        self._attempt_runner = ReviewAttemptRunner(dependencies)
        self._phase_sequence_runner = PhaseSequenceRunner(dependencies)

    def run(self, command: RunMultiPhaseReviewCommand) -> CodeReview:
        """Run a domain command through the full review orchestration."""
        if self._dependencies.chat_client is not None:
            self._dependencies.chat_client.reset_budget()
        return self._attempt_runner.run(
            command,
            phase_callback=self._phase_sequence_runner.run,
        )
