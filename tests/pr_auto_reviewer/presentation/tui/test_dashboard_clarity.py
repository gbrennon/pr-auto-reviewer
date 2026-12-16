from __future__ import annotations

from inspect import getfile
from pathlib import Path

import pytest
from textual.containers import Horizontal
from textual.widgets import Button

from pr_auto_reviewer.application.dtos.responses.daemon_status_snapshot import (
    DaemonStatusSnapshot,
)
from pr_auto_reviewer.domain.value_objects.active_review_progress import (
    ActiveReviewProgress,
)
from pr_auto_reviewer.domain.value_objects.daemon_runtime_status import (
    DaemonRuntimeStatus,
)
from pr_auto_reviewer.domain.value_objects.daemon_state import DaemonState
from pr_auto_reviewer.presentation.tui.components.navigation import NavigationButton
from pr_auto_reviewer.presentation.tui.screens.log_screen import LogScreen
from pr_auto_reviewer.presentation.tui.screens.repositories_screen import (
    RepositoriesScreen,
)
from pr_auto_reviewer.presentation.tui.screens.settings_screen import SettingsScreen
from pr_auto_reviewer.presentation.tui.screens.status_dashboard import StatusDashboard
from pr_auto_reviewer.presentation.tui.settings_models import RepositoryCredentialStatus
from tests.pr_auto_reviewer.presentation.tui.test_status_dashboard import FakeSettings


class TestDashboardClarity:
    @pytest.mark.asyncio
    async def test_active_review_uses_explicit_initialization_labels(self) -> None:
        review = ActiveReviewProgress(
            repository="forgejo:gbrennon/good-news-everyone",
            pr_number=28,
            pr_title="feat(omp): notify when ask tool starts",
            head_sha="11f4e6c25fad36a70b29b0a02779d909f86c4c43",
            started_at="2026-12-04T23:36:21.409103+00:00",
            phase_name="starting",
            subagent_role="starting",
            last_tool_call="read_file",
            last_tool_args='{"args": "src/index.ts"}',
        )
        status = DaemonRuntimeStatus(
            pid=1,
            daemon_mode=True,
            state=DaemonState.REVIEWING,
            updated_at=review.started_at,
            poll_interval_seconds=30,
            allowed_repositories=(review.repository,),
            current_review=review,
        )
        snapshot = DaemonStatusSnapshot(status, True, status.allowed_repositories, ())

        async with StatusDashboard(lambda: snapshot).run_test() as pilot:
            summary = str(pilot.app.query_one("#active-review-summary").render())
            await pilot.press("i")
            details = str(pilot.app.screen.query_one("#active-review").render())

        assert "Initializing" in summary
        assert "Not started" in summary
        assert "starting" not in summary
        assert "Phase: Initializing" in details
        assert "Agent: Not assigned" in details
        assert "Turn: Not started" in details
        assert "Latest action: read_file" in details
        assert "starting" not in details

    @pytest.mark.asyncio
    async def test_error_panel_explains_empty_review_and_next_step(self) -> None:
        status = DaemonRuntimeStatus(
            pid=1,
            daemon_mode=True,
            state=DaemonState.ERROR,
            updated_at="2026-12-04T23:36:21+00:00",
            poll_interval_seconds=30,
            allowed_repositories=(),
            last_error=(
                "Review for forgejo:gbrennon/pr-auto-reviewer#310 at head "
                "a2984cdb8eaca4aa521d0b1823b96d57823f599f failed: "
                "ReviewVerdictError: Review completed without findings; "
                "no publishable review exists."
            ),
        )
        snapshot = DaemonStatusSnapshot(status, True, (), ())

        async with StatusDashboard(lambda: snapshot).run_test() as pilot:
            error = str(pilot.app.query_one("#error").render())

        assert "Review completed without a publishable result" in error
        assert "PR forgejo:gbrennon/pr-auto-reviewer#310" in error
        assert "head a2984cdb" in error
        assert "rejected findings or encountered incomplete file coverage" in error
        assert "Next step: Open Logs" in error
        assert "ReviewVerdictError" in error

    @pytest.mark.asyncio
    async def test_log_screen_shows_recent_service_logs(self) -> None:
        snapshot = DaemonStatusSnapshot(None, False, (), ())

        async with StatusDashboard(
            lambda: snapshot,
            log_provider=lambda: "12:00:01 INFO review started\n12:00:02 INFO review finished",
        ).run_test() as pilot:
            await pilot.press("l")
            assert isinstance(pilot.app.screen, LogScreen)
            logs = str(pilot.app.screen.query_one("#logs").render())

        assert "review started" in logs
        assert "review finished" in logs

    @pytest.mark.asyncio
    async def test_repository_screen_exposes_management_and_credential_status(self) -> None:
        snapshot = DaemonStatusSnapshot(
            None,
            False,
            ("forgejo:owner/repo",),
            (),
        )
        settings = FakeSettings()
        settings.repository_statuses = (
            RepositoryCredentialStatus("forgejo:owner/repo", "global", "missing"),
        )

        async with StatusDashboard(lambda: snapshot, settings=settings).run_test() as pilot:
            await pilot.press("g")
            assert isinstance(pilot.app.screen, RepositoriesScreen)
            action_row = pilot.app.screen.query_one(".button-row", Horizontal)
            assert next(iter(pilot.app.screen.children)) is action_row
            manage = action_row.query_one("#manage-repositories", NavigationButton)
            assert manage.id == "manage-repositories"
            assert "reviewer: missing" in str(
                pilot.app.screen.query_one("#registered-repositories").render()
            )
            await pilot.click("#manage-repositories")
            assert pilot.app.screen.query_one("#title")
            await pilot.press("q")

    @pytest.mark.asyncio
    async def test_dashboard_stylesheet_loads_shared_button_rules(self) -> None:
        snapshot = DaemonStatusSnapshot(None, False, (), ())
        css_path = str(StatusDashboard.CSS_PATH)
        assert css_path == "dashboard.tcss"
        stylesheet_path = Path(getfile(StatusDashboard)).with_name(css_path)
        stylesheet = stylesheet_path.read_text()

        assert ".button-row" in stylesheet
        assert "Button" in stylesheet
        assert all(
            not line.lstrip().startswith("#")
            for line in stylesheet.splitlines()
            if line.strip()
        )

        async with StatusDashboard(
            lambda: snapshot, settings=FakeSettings()
        ).run_test() as pilot:
            await pilot.press("e")
            screen = pilot.app.screen
            assert isinstance(screen, SettingsScreen)
            action_row = screen.query_one(".button-row", Horizontal)
            assert next(iter(screen.children)) is action_row
            button = screen.query_one("#general-settings", Button)
            assert str(button.styles.height) == "3"
            assert button.styles.margin.left == 1
            assert "round" in str(button.styles.border)
