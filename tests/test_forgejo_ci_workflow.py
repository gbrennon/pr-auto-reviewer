"""Contract tests for the Forgejo CI workflow."""

from pathlib import Path
from typing import Any, cast

import yaml


class TestForgejoCiWorkflow:
    """Verify the repository CI workflow keeps every validation gate."""

    @staticmethod
    def _load_workflow() -> dict[str, Any]:
        workflow_path = Path(__file__).parents[1] / ".forgejo" / "workflows" / "ci.yml"
        workflow = yaml.safe_load(workflow_path.read_text())
        assert isinstance(workflow, dict)
        return cast(dict[str, Any], workflow)

    def test_preserves_push_and_pull_request_triggers(self) -> None:
        """Push and pull-request triggers retain their branch filters."""
        workflow = self._load_workflow()
        triggers = workflow.get("on") or cast(dict[Any, Any], workflow).get(True)

        assert triggers == {
            "push": {"branches": ["main", "release/**"]},
            "pull_request": {"branches": ["main", "release/**"]},
        }

    def test_runs_locked_python_validation_gates(self) -> None:
        """The test job installs Python and runs every required gate."""
        workflow = self._load_workflow()
        steps = workflow["jobs"]["test"]["steps"]
        setup_python = next(step for step in steps if step.get("name") == "Set up Python")
        commands = "\n".join(step.get("run", "") for step in steps)

        assert steps[0] == {"uses": "actions/checkout@v6"}
        assert setup_python["with"]["python-version"] == "3.14.7"
        assert "uv sync --locked" in commands
        assert "uv run pytest tests/ -x -q" in commands
        assert "uv run ruff check src/ tests/" in commands
        assert "uv run --with semgrep==1.188.0 semgrep" in commands
        assert "uv run --with mypy mypy src/" not in commands
        assert "pyright" not in commands

    def test_documents_type_check_policy(self) -> None:
        """The workflow explains why no unsupported type checker runs."""
        workflow_path = Path(__file__).parents[1] / ".forgejo" / "workflows" / "ci.yml"

        assert (
            "Type-check policy: no supported type-check dependency is configured"
            in workflow_path.read_text()
        )

    def test_validation_failures_are_not_suppressed(self) -> None:
        """Validation commands cannot be made successful by workflow suppression."""
        workflow = self._load_workflow()
        workflow_text = yaml.safe_dump(workflow)

        assert "continue-on-error" not in workflow_text
        assert "|| true" not in workflow_text
        assert "; true" not in workflow_text
