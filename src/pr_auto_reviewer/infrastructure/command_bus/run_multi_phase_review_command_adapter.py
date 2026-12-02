"""Adapt domain multi-phase commands to the internal runner port."""

from pr_auto_reviewer.application.ports.outbound.multi_phase_review_command_runner_port import (
    MultiPhaseReviewCommandRunnerPort,
)
from pr_auto_reviewer.domain.messages.commands.run_multi_phase_review_command import (
    RunMultiPhaseReviewCommand,
)
from pr_auto_reviewer.domain.value_objects.code_review import CodeReview


class RunMultiPhaseReviewCommandAdapter:
    """Dispatch unchanged domain commands to the application runner."""

    def __init__(self, runner: MultiPhaseReviewCommandRunnerPort) -> None:
        self._runner = runner

    def execute(self, command: RunMultiPhaseReviewCommand) -> CodeReview:
        """Run the unchanged command through the internal runner seam."""
        return self._runner.run(command)
