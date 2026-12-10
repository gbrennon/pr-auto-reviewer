from __future__ import annotations

from pathlib import Path

import pytest

from pr_auto_reviewer.application.services.agent_conversation_coverage_tracker import (
    CoverageTracker,
)


class TestCoverageTracker:
    """Coverage target selection excludes dependency lockfiles."""

    @pytest.mark.parametrize(
        "lock_name",
        [
            "package-lock.json",
            "yarn.lock",
            "pnpm-lock.yaml",
            "Cargo.lock",
            "uv.lock",
        ],
    )
    def test_lockfiles_do_not_consume_coverage_targets(
        self, tmp_path: Path, lock_name: str,
    ) -> None:
        source = tmp_path / "src" / "app.py"
        source.parent.mkdir()
        source.write_text("value = 1\n")
        lockfile = tmp_path / lock_name
        lockfile.write_text("dependency = 1\n")
        paths = [lock_name, "src/app.py"]

        facts = CoverageTracker().discover(
            tmp_path,
            paths,
            tuple(paths),
        )

        assert facts.readable_changed_files == ("src/app.py",)
        assert facts.readable_coverage_files == ("src/app.py",)
