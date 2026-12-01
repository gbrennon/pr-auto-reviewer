"""Factory seam for repository exploration tool executors."""

from pathlib import Path
from typing import Protocol

from .tool_execution_port import ToolExecutionPort


class ToolExecutionFactoryPort(Protocol):
    """Create a tool executor for one checked-out repository."""

    def create(
        self,
        repo_path: Path,
        changed_files: tuple[str, ...],
    ) -> ToolExecutionPort:
        """Return the executor used by a conversation's internal command."""
        ...
