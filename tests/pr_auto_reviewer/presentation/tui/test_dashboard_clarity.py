from __future__ import annotations

import pytest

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
from pr_auto_reviewer.presentation.tui.log_screen import LogScreen
from pr_auto_reviewer.presentation.tui.navigation import (
    NavigationContainer,
    NavigationOrientation,
)
from pr_auto_reviewer.presentation.tui.repositories_screen import RepositoriesScreen
from pr_auto_reviewer.presentation.tui.settings_models import RepositoryCredentialStatus
from pr_auto_reviewer.presentation.tui.status_dashboard import StatusDashboard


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
    async def test_active_review_shows_lifecycle_activity(self) -> None:
        review = ActiveReviewProgress(
            repository="forgejo:gbrennon/prar",
            pr_number=365,
            pr_title="fix review lifecycle",
            head_sha="abcdef1234567",
            started_at="2026-12-24T13:00:00+00:00",
            phase_name="Bug Hunt — Diff",
            phase_index=2,
            total_phases=5,
            subagent_role="engineer",
            current_turn=4,
            max_turns=30,
            last_tool_call="read_file",
            lifecycle_state="paused",
            activity_message="Waiting for the next polling cycle",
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
            await pilot.press("i")
            details = str(pilot.app.screen.query_one("#active-review").render())

        assert "Lifecycle: PAUSED" in details
        assert "Activity: Waiting for the next polling cycle" in details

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
                "Review for forgejo:gbrennon/prar#310 at head "
                "a2984cdb8eaca4aa521d0b1823b96d57823f599f failed: "
                "ReviewVerdictError: Review completed without findings; "
                "no publishable review exists."
            ),
        )
        snapshot = DaemonStatusSnapshot(status, True, (), ())

        async with StatusDashboard(lambda: snapshot).run_test() as pilot:
            error = str(pilot.app.query_one("#error").render())

        assert "Review completed without a publishable result" in error
        assert "PR forgejo:gbrennon/prar#310" in error
        assert "head a2984cdb" in error
        assert "rejected findings or encountered incomplete file coverage" in error
        assert "Next step: Open Logs" in error
        assert "ReviewVerdictError" in error

    @pytest.mark.asyncio
    async def test_log_screen_shows_recent_service_logs(self) -> None:
        snapshot = DaemonStatusSnapshot(None, False, (), ())

        async with StatusDashboard(
            lambda: snapshot,
            log_provider=lambda: (
                "12:00:01 INFO review started\n12:00:02 INFO review finished"
            ),
        ).run_test() as pilot:
            await pilot.press("l")
            assert isinstance(pilot.app.screen, LogScreen)
            logs = pilot.app.screen.query_one("#logs").render_line(0).text

        assert "review started" in logs

    @pytest.mark.asyncio
    async def test_repository_screen_exposes_management_and_credential_status(
        self,
    ) -> None:
        snapshot = DaemonStatusSnapshot(
            None,
            False,
            ("forgejo:owner/repo",),
            (),
        )
        settings = type(
            "Settings",
            (),
            {
                "list_repositories": lambda self: (
                    RepositoryCredentialStatus(
                        "forgejo:owner/repo", "global", "missing"
                    ),
                ),
            },
        )()

        async with StatusDashboard(
            lambda: snapshot, settings=settings
        ).run_test() as pilot:
            await pilot.press("g")
            assert isinstance(pilot.app.screen, RepositoriesScreen)
            layout = pilot.app.screen.query_one(
                "#repository-layout", NavigationContainer
            )
            assert layout.orientation is NavigationOrientation.VERTICAL
            components = pilot.app.screen.query_one(
                "#repository-components", NavigationContainer
            )
            assert components.orientation is NavigationOrientation.HORIZONTAL
            assert "reviewer: missing" in str(
                pilot.app.screen.query_one("#registered-repositories").render()
            )
            await pilot.press("m")
            assert pilot.app.screen.query_one("#title")
            await pilot.press("q")
