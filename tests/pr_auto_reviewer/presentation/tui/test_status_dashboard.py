from __future__ import annotations

from dataclasses import replace

import pytest
from textual.app import ComposeResult
from textual.screen import Screen
from textual.widgets import Button, Input, Select

from pr_auto_reviewer.application.dtos.responses.daemon_status_snapshot import (
    DaemonStatusSnapshot,
)
from pr_auto_reviewer.domain.entities.api_access_capability import (
    ApiAccessCapability,
)
from pr_auto_reviewer.domain.value_objects.active_review_progress import (
    ActiveReviewProgress,
)
from pr_auto_reviewer.domain.value_objects.capability_suspension import (
    CapabilitySuspension,
)
from pr_auto_reviewer.domain.value_objects.daemon_runtime_status import (
    DaemonRuntimeStatus,
)
from pr_auto_reviewer.domain.value_objects.daemon_state import DaemonState
from pr_auto_reviewer.presentation.tui.active_review_screen import ActiveReviewScreen
from pr_auto_reviewer.presentation.tui.capabilities_screen import CapabilitiesScreen
from pr_auto_reviewer.presentation.tui.general_settings_screen import (
    GeneralSettingsScreen,
)
from pr_auto_reviewer.presentation.tui.navigation import NavigationMode
from pr_auto_reviewer.presentation.tui.quit_confirmation_screen import (
    QuitConfirmationScreen,
)
from pr_auto_reviewer.presentation.tui.repositories_screen import RepositoriesScreen
from pr_auto_reviewer.presentation.tui.screen_directory_screen import (
    ScreenDirectoryScreen,
)
from pr_auto_reviewer.presentation.tui.settings_models import (
    RepositoryCredentialStatus,
    SettingsSnapshot,
)
from pr_auto_reviewer.presentation.tui.status_dashboard import StatusDashboard


class FocusNavigationScreen(Screen[None]):
    def compose(self) -> ComposeResult:
        yield Button("First", id="first")
        yield Button("Second", id="second")


class FakeSettings:
    def __init__(self) -> None:
        self.writes: list[tuple[str, str]] = []
        self.global_error: str | None = None
        self.global_credentials: list[tuple[str, str, str]] = []
        self.repository_credentials: list[tuple[str, str, str]] = []
        self.repositories: list[str] = []
        self.repository_statuses: tuple[RepositoryCredentialStatus, ...] = ()
        self.snapshot_value = SettingsSnapshot(
            values=(("poll_interval", "60"),),
            secret_names=("GITHUB_TOKEN",),
        )

    def snapshot(self) -> SettingsSnapshot:
        return self.snapshot_value

    def write(self, name: str, raw_value: str) -> None:
        self.writes.append((name, raw_value))

    def unset(self, name: str) -> None:
        self.writes.append((name, ""))

    def save_global_credential(self, platform: str, role: str, token: str) -> None:
        if self.global_error is not None:
            raise ValueError(self.global_error)
        self.global_credentials.append((platform, role, token))

    def save_repository_credentials(
        self,
        repository: str,
        manager_token: str,
        reviewer_token: str,
    ) -> None:
        self.repository_credentials.append((repository, manager_token, reviewer_token))

    def list_repositories(self) -> tuple[RepositoryCredentialStatus, ...]:
        if self.repository_statuses:
            return self.repository_statuses
        return tuple(
            RepositoryCredentialStatus(repository, "missing", "missing")
            for repository in self.repositories
        )

    def add_repository(self, repository: str) -> None:
        self.repositories.append(repository)

    def remove_repository(self, repository: str) -> None:
        self.repositories.remove(repository)


class TestStatusDashboard:
    @pytest.mark.asyncio
    async def test_settings_panel_shows_secret_storage_setup_error(self) -> None:
        snapshot = DaemonStatusSnapshot(
            runtime_status=None,
            daemon_alive=False,
            allowed_repositories=(),
            capabilities=(),
        )
        settings = FakeSettings()
        settings.snapshot_value = SettingsSnapshot(
            values=(("poll_interval", "60"),),
            secret_names=(),
            secret_error="PR_AUTO_REVIEWER_ENCRYPTION_KEY is required",
        )

        async with StatusDashboard(
            lambda: snapshot, settings=settings
        ).run_test() as pilot:
            await pilot.press("e")
            await pilot.press("g")
            screen = pilot.app.screen
            assert isinstance(screen, GeneralSettingsScreen)
            rendered = str(screen.query_one("#settings-list").render())
            assert "Secret storage unavailable" in rendered
            assert "PR_AUTO_REVIEWER_ENCRYPTION_KEY is required" in rendered
            await pilot.press("escape")

    @pytest.mark.asyncio
    async def test_changes_navigation_mode_from_settings_panel(self) -> None:
        snapshot = DaemonStatusSnapshot(
            runtime_status=None,
            daemon_alive=False,
            allowed_repositories=(),
            capabilities=(),
        )
        settings = FakeSettings()

        async with StatusDashboard(
            lambda: snapshot, settings=settings
        ).run_test() as pilot:
            await pilot.press("e")
            await pilot.press("g")
            screen = pilot.app.screen
            assert isinstance(screen, GeneralSettingsScreen)
            screen.query_one("#navigation-mode").value = "vim"
            await pilot.pause()
            assert ("TUI_NAVIGATION_MODE", "vim") in settings.writes
            await pilot.press("backspace")

    @pytest.mark.asyncio
    async def test_supports_refresh_pause_and_settings_actions(self) -> None:
        snapshot = DaemonStatusSnapshot(
            runtime_status=None,
            daemon_alive=False,
            allowed_repositories=(),
            capabilities=(),
        )
        settings = FakeSettings()

        async with StatusDashboard(lambda: snapshot, settings=settings).run_test(
            size=(120, 40)
        ) as pilot:
            await pilot.press("p")
            assert (
                "paused" in str(pilot.app.query_one("#action-status").render()).lower()
            )
            await pilot.press("p")
            assert "live" in str(pilot.app.query_one("#action-status").render()).lower()
            await pilot.press("e")
            await pilot.press("g")
            screen = pilot.app.screen
            assert isinstance(screen, GeneralSettingsScreen)
            screen.query_one("#setting-key", Select).value = "poll_interval"
            screen.query_one("#setting-value", Input).value = "new-secret"
            await pilot.press("ctrl+s")
            assert settings.writes == [
                ("TUI_NAVIGATION_MODE", "arrows"),
                ("poll_interval", "new-secret"),
            ]
            assert "new-secret" not in str(screen.render())
            await pilot.press("escape")

    @pytest.mark.asyncio
    async def test_renders_provider_error_without_crashing(self) -> None:
        def failing_provider() -> DaemonStatusSnapshot:
            raise RuntimeError("status store unavailable")

        async with StatusDashboard(failing_provider).run_test() as pilot:
            assert "status store unavailable" in str(
                pilot.app.query_one("#error").render()
            )
            await pilot.press("escape")

    @pytest.mark.asyncio
    async def test_automatically_refreshes_from_provider_on_timer(self) -> None:
        initial = DaemonStatusSnapshot(
            runtime_status=None,
            daemon_alive=False,
            allowed_repositories=(),
            capabilities=(),
        )
        updated_status = DaemonRuntimeStatus(
            pid=1234,
            daemon_mode=True,
            state=DaemonState.IDLE,
            updated_at="2026-11-09T18:00:00Z",
            poll_interval_seconds=60,
            allowed_repositories=(),
            current_cycle=1,
        )
        updated = replace(initial, runtime_status=updated_status, daemon_alive=True)
        snapshots = iter((initial, updated, updated))

        async with StatusDashboard(lambda: next(snapshots)).run_test() as pilot:
            await pilot.pause(delay=1.1)
            assert "IDLE / WAITING" in str(pilot.app.query_one("#state").render())
            await pilot.press("escape")

    @pytest.mark.asyncio
    async def test_refreshes_widget_content_from_new_snapshot(self) -> None:
        initial = DaemonStatusSnapshot(
            runtime_status=None,
            daemon_alive=False,
            allowed_repositories=(),
            capabilities=(),
        )
        updated_status = DaemonRuntimeStatus(
            pid=1234,
            daemon_mode=True,
            state=DaemonState.IDLE,
            updated_at="2026-11-09T18:00:00Z",
            poll_interval_seconds=17,
            allowed_repositories=(),
            current_cycle=3,
        )
        updated = replace(initial, runtime_status=updated_status, daemon_alive=True)
        snapshots = iter((initial, updated))

        async with StatusDashboard(lambda: next(snapshots)).run_test() as pilot:
            titles = [
                str(widget.render()) for widget in pilot.app.query(".panel-title")
            ]
            assert titles == [
                "State",
                "Daemon details",
                "Active review",
                "Refresh status",
                "Errors",
                "Refresh time",
            ]
            assert "Stopwatch:" not in str(
                pilot.app.query_one("#daemon-details").render()
            )
            assert "STOPPED" in str(pilot.app.query_one("#state").render())
            assert "Poll interval: unavailable" in str(
                pilot.app.query_one("#daemon-details").render()
            )
            pilot.app.refresh_status()
            assert "IDLE / WAITING" in str(pilot.app.query_one("#state").render())
            assert "Poll interval: 17s" in str(
                pilot.app.query_one("#daemon-details").render()
            )
            assert "Stopwatch:" in str(pilot.app.query_one("#daemon-details").render())
            await pilot.press("escape")

    @pytest.mark.asyncio
    async def test_renders_live_error_status_and_message(self) -> None:
        status = DaemonRuntimeStatus(
            pid=1234,
            daemon_mode=True,
            state=DaemonState.ERROR,
            updated_at="2026-11-09T18:00:00Z",
            poll_interval_seconds=60,
            allowed_repositories=(),
            current_cycle=2,
            last_error="repository fetch failed",
        )
        snapshot = DaemonStatusSnapshot(
            runtime_status=status,
            daemon_alive=True,
            allowed_repositories=(),
            capabilities=(),
        )

        async with StatusDashboard(lambda: snapshot).run_test() as pilot:
            state_text = str(pilot.app.query_one("#state").render())
            error_text = str(pilot.app.query_one("#error").render())
            assert "ERROR / RETRYING" in state_text
            assert "IDLE / WAITING" not in state_text
            assert "repository fetch failed" in error_text
            await pilot.press("escape")

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("mode", "next_key", "previous_key"),
        (
            (NavigationMode.VIM, "j", "k"),
            (NavigationMode.EMACS, "ctrl+n", "ctrl+p"),
        ),
    )
    async def test_global_navigation_moves_focus_on_active_screen(
        self,
        mode: NavigationMode,
        next_key: str,
        previous_key: str,
    ) -> None:
        snapshot = DaemonStatusSnapshot(
            runtime_status=None,
            daemon_alive=False,
            allowed_repositories=(),
            capabilities=(),
        )

        async with StatusDashboard(
            lambda: snapshot,
            navigation_mode=mode,
        ).run_test() as pilot:
            pilot.app.push_screen(FocusNavigationScreen())
            await pilot.pause()
            screen = pilot.app.screen
            first = screen.query_one("#first", Button)
            second = screen.query_one("#second", Button)
            first.focus()

            await pilot.press(next_key)
            assert pilot.app.focused is second
            await pilot.press(previous_key)
            assert pilot.app.focused is first

    @pytest.mark.asyncio
    async def test_arrows_mode_preserves_standard_focus_navigation(self) -> None:
        snapshot = DaemonStatusSnapshot(
            runtime_status=None,
            daemon_alive=False,
            allowed_repositories=(),
            capabilities=(),
        )

        async with StatusDashboard(
            lambda: snapshot,
            navigation_mode=NavigationMode.ARROWS,
        ).run_test() as pilot:
            pilot.app.push_screen(FocusNavigationScreen())
            await pilot.pause()
            screen = pilot.app.screen
            first = screen.query_one("#first", Button)
            second = screen.query_one("#second", Button)
            first.focus()

            await pilot.press("j")
            assert pilot.app.focused is first
            await pilot.press("tab")
            assert pilot.app.focused is second

    @pytest.mark.asyncio
    async def test_renders_snapshot_panels_with_review_and_capability_details(
        self,
    ) -> None:
        review = ActiveReviewProgress(
            repository="github:acme/widget",
            pr_number=7,
            pr_title="Improve widget",
            head_sha="abc123",
            started_at="2026-11-29T10:00:00Z",
            phase_name="Review",
            phase_index=2,
            total_phases=4,
            subagent_role="security",
            current_turn=3,
            max_turns=8,
            last_tool_call="git diff",
        )
        status = DaemonRuntimeStatus(
            pid=1234,
            daemon_mode=True,
            state=DaemonState.REVIEWING,
            updated_at="2026-11-29T10:01:00Z",
            poll_interval_seconds=30,
            allowed_repositories=("github:acme/widget",),
            current_cycle=9,
            current_review=review,
        )
        capability = ApiAccessCapability(
            platform="github",
            role="reviewer",
            source_name="GITHUB_TOKEN",
            scope="acme/widget",
            suspension=CapabilitySuspension(
                suspended_until=200.0,
                resource="core",
                remaining=17,
                limit=60,
                reason="rate limit",
            ),
        )
        snapshot = DaemonStatusSnapshot(
            runtime_status=status,
            daemon_alive=True,
            allowed_repositories=status.allowed_repositories,
            capabilities=(capability,),
        )

        async with StatusDashboard(lambda: snapshot).run_test() as pilot:
            assert "PID: 1234" in str(pilot.app.query_one("#daemon-details").render())
            assert "Cycle: 9" in str(pilot.app.query_one("#daemon-details").render())
            assert "github:acme/widget" in str(
                pilot.app.query_one("#active-review-summary").render()
            )
            assert not pilot.app.query("#allowed-repositories")
            assert not pilot.app.query("#capabilities")

            await pilot.press("i")
            assert isinstance(pilot.app.screen, ActiveReviewScreen)
            active_review = str(pilot.app.screen.query_one("#active-review").render())
            assert "github:acme/widget" in active_review
            assert "#7" in active_review
            assert "Phase: Review (2/4)" in active_review
            assert "Agent: security" in active_review
            assert "Turn: 3/8" in active_review
            assert "git diff" in active_review
            await pilot.press("escape")

            await pilot.press("g")
            assert isinstance(pilot.app.screen, RepositoriesScreen)
            assert "github:acme/widget" in str(
                pilot.app.screen.query_one("#allowed-repositories").render()
            )
            await pilot.press("escape")

            await pilot.press("c")
            assert isinstance(pilot.app.screen, CapabilitiesScreen)
            capabilities = str(pilot.app.screen.query_one("#capabilities").render())
            assert "reviewer" in capabilities
            assert "17s" in capabilities
            await pilot.press("escape")

    @pytest.mark.asyncio
    async def test_shows_starting_progress_before_phase_event(self) -> None:
        review = ActiveReviewProgress(
            repository="forgejo:acme/widget",
            pr_number=8,
            pr_title="Start review",
            head_sha="def456",
            started_at="2026-11-30T10:00:00Z",
        )
        status = DaemonRuntimeStatus(
            pid=1235,
            daemon_mode=True,
            state=DaemonState.REVIEWING,
            updated_at="2026-11-30T10:00:01Z",
            poll_interval_seconds=30,
            allowed_repositories=("forgejo:acme/widget",),
            current_review=review,
        )
        snapshot = DaemonStatusSnapshot(
            runtime_status=status,
            daemon_alive=True,
            allowed_repositories=status.allowed_repositories,
            capabilities=(),
        )

        async with StatusDashboard(lambda: snapshot).run_test() as pilot:
            await pilot.press("i")
            active_review = str(pilot.app.screen.query_one("#active-review").render())
            assert "Phase: Initializing" in active_review
            assert "Agent: Not assigned" in active_review
            assert "Turn: Not started" in active_review
            assert "starting" not in active_review

    @pytest.mark.asyncio
    async def test_dashboard_panels_render_at_constrained_size(self) -> None:
        snapshot = DaemonStatusSnapshot(
            runtime_status=None,
            daemon_alive=False,
            allowed_repositories=(),
            capabilities=(),
        )

        async with StatusDashboard(lambda: snapshot).run_test(size=(40, 10)) as pilot:
            for panel_id in (
                "#state",
                "#daemon-details",
                "#active-review-summary",
                "#action-status",
            ):
                assert pilot.app.query_one(panel_id).region.width > 0
            await pilot.press("escape")

    @pytest.mark.asyncio
    async def test_opens_command_palette_with_terminal_safe_key(self) -> None:
        snapshot = DaemonStatusSnapshot(
            runtime_status=None,
            daemon_alive=False,
            allowed_repositories=(),
            capabilities=(),
        )

        async with StatusDashboard(lambda: snapshot).run_test() as pilot:
            await pilot.press("f1")
            await pilot.pause()
            assert pilot.app.screen.id == "--command-palette"
            await pilot.press("escape")
            await pilot.press("escape")

    @pytest.mark.asyncio
    async def test_opens_command_palette_with_ctrl_o(self) -> None:
        snapshot = DaemonStatusSnapshot(
            runtime_status=None,
            daemon_alive=False,
            allowed_repositories=(),
            capabilities=(),
        )

        async with StatusDashboard(lambda: snapshot).run_test() as pilot:
            await pilot.press("ctrl+o")
            await pilot.pause()
            assert pilot.app.screen.id == "--command-palette"
            await pilot.press("escape")
            await pilot.press("escape")


@pytest.mark.asyncio
async def test_screen_directory_follows_cli_groups() -> None:
    snapshot = DaemonStatusSnapshot(None, False, (), ())

    async with StatusDashboard(
        lambda: snapshot, settings=FakeSettings(), log_provider=lambda: ""
    ).run_test() as pilot:
        await pilot.press("n")
        assert isinstance(pilot.app.screen, ScreenDirectoryScreen)
        screen = pilot.app.screen
        screen.query_one("#screen-group").value = "repo"
        await pilot.pause()
        screen.query_one("#screen-entry").value = "repositories"
        await pilot.pause()
        assert isinstance(pilot.app.screen, RepositoriesScreen)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "key",
    ("r", "p", "i", "g", "c", "l", "e", "f1", "ctrl+o"),
)
async def test_dashboard_bindings_are_inactive_on_nested_screens(
    key: str,
) -> None:
    snapshot = DaemonStatusSnapshot(
        runtime_status=None,
        daemon_alive=False,
        allowed_repositories=(),
        capabilities=(),
    )

    async with StatusDashboard(
        lambda: snapshot,
        settings=FakeSettings(),
    ).run_test() as pilot:
        await pilot.press("g")
        nested_screen = pilot.app.screen

        await pilot.press(key)

        assert pilot.app.screen is nested_screen


@pytest.mark.asyncio
async def test_repositories_overview_places_management_row_before_title() -> None:
    snapshot = DaemonStatusSnapshot(
        runtime_status=None,
        daemon_alive=False,
        allowed_repositories=(),
        capabilities=(),
    )

    async with StatusDashboard(
        lambda: snapshot,
        settings=FakeSettings(),
    ).run_test() as pilot:
        await pilot.press("g")
        screen = pilot.app.screen
        assert isinstance(screen, RepositoriesScreen)
        assert screen.query_one("KeyHintBar")
        layout = screen.query_one("#repository-layout")
        assert layout.children.index(screen.query_one(".detail-title")) == 0
        assert not screen.query(Button)


@pytest.mark.asyncio
async def test_emacs_quit_sequence_opens_confirmation_modal() -> None:
    snapshot = DaemonStatusSnapshot(
        runtime_status=None,
        daemon_alive=False,
        allowed_repositories=(),
        capabilities=(),
    )

    async with StatusDashboard(
        lambda: snapshot,
        navigation_mode=NavigationMode.EMACS,
    ).run_test() as pilot:
        await pilot.press("ctrl+x")
        await pilot.press("ctrl+c")

        assert isinstance(pilot.app.screen, QuitConfirmationScreen)
        dialog = pilot.app.screen.query_one("#quit-dialog")
        assert pilot.app.screen.query_one("KeyHintBar")
        assert dialog.children[0].id == "quit-title"
