"""Create repository exploration tools for agent conversations."""

from pathlib import Path

from pr_auto_reviewer.application.ports.outbound.tool_execution_factory_port import (
    ToolExecutionFactoryPort,
)
from pr_auto_reviewer.application.ports.outbound.tool_execution_port import (
    ToolExecutionPort,
)
from pr_auto_reviewer.infrastructure.llm.exploration_tool_service import (
    ExplorationToolService,
)


class ExplorationToolExecutionFactory(ToolExecutionFactoryPort):
    """Create exploration executors scoped to one checked-out repository."""

    def create(
        self,
        repo_path: Path,
        changed_files: tuple[str, ...],
    ) -> ToolExecutionPort:
        """Return an executor for a primitive conversation request."""
        return ExplorationToolService(
            repo_path,
            changed_files=list(changed_files),
        )
