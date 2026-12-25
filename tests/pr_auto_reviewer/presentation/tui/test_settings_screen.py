from __future__ import annotations

import pytest
from textual.widgets import Button, Input, Select

from pr_auto_reviewer.application.dtos.responses.daemon_status_snapshot import (
    DaemonStatusSnapshot,
)
from pr_auto_reviewer.presentation.tui.button_row import TuiButtonRow
from pr_auto_reviewer.presentation.tui.general_settings_screen import (
    GeneralSettingsScreen,
)
from pr_auto_reviewer.presentation.tui.global_credentials_screen import (
    GlobalCredentialsScreen,
)
from pr_auto_reviewer.presentation.tui.navigation import (
    NavigationButton,
    NavigationInput,
    NavigationMode,
)
from pr_auto_reviewer.presentation.tui.repository_credentials_screen import (
    RepositoryCredentialsScreen,
)
from pr_auto_reviewer.presentation.tui.repository_management_screen import (
    RepositoryManagementScreen,
)
from pr_auto_reviewer.presentation.tui.repository_removal_screen import (
    RepositoryRemovalScreen,
)
from pr_auto_reviewer.presentation.tui.settings_models import (
    RepositoryCredentialStatus,
    SettingsSnapshot,
)
from pr_auto_reviewer.presentation.tui.settings_screen import SettingsScreen
from pr_auto_reviewer.presentation.tui.status_dashboard import StatusDashboard
from tests.pr_auto_reviewer.presentation.tui.test_status_dashboard import FakeSettings


class TestSettingsScreen:
    """Verify explicit settings navigation and credential forms."""

    @pytest.mark.asyncio
    async def test_home_actions_render_at_constrained_size(self) -> None:
        snapshot = DaemonStatusSnapshot(
            runtime_status=None,
            daemon_alive=False,
            allowed_repositories=(),
            capabilities=(),
        )

        async with StatusDashboard(
            lambda: snapshot,
            settings=FakeSettings(),
        ).run_test(size=(48, 12)) as pilot:
            await pilot.press("e")
            screen = pilot.app.screen
            assert isinstance(screen, SettingsScreen)
            assert screen.query_one("KeyHintBar")
            assert screen.children.index(screen.query_one("#settings-title")) == 0
            assert not screen.query(Button)

    @pytest.mark.asyncio
    async def test_general_settings_iterates_known_keys_and_masks_secrets(self) -> None:
        snapshot = DaemonStatusSnapshot(
            runtime_status=None,
            daemon_alive=False,
            allowed_repositories=(),
            capabilities=(),
        )
        settings = FakeSettings()
        settings.snapshot_value = SettingsSnapshot(
            values=(("daemon.debug", "1"), ("llm.model", "qwen")),
            secret_names=("GITHUB_MANAGER_TOKEN", "PR_AUTO_REVIEWER_ENCRYPTION_KEY"),
            secret_error="PR_AUTO_REVIEWER_ENCRYPTION_KEY is required",
        )

        async with StatusDashboard(
            lambda: snapshot, settings=settings
        ).run_test() as pilot:
            await pilot.press("e")
            await pilot.press("g")
            screen = pilot.app.screen
            assert isinstance(screen, GeneralSettingsScreen)
            assert screen.query_one("KeyHintBar")
            assert screen.children.index(screen.query_one("#settings-title")) == 0
            key_select = screen.query_one("#setting-key", Select)
            value_input = screen.query_one("#setting-value", Input)
            assert key_select.value == "daemon.debug"
            assert value_input.value == "1"
            key_select.value = "PR_AUTO_REVIEWER_ENCRYPTION_KEY"
            await pilot.pause()
            assert value_input.value == ""
            assert (
                "Secret storage unavailable: PR_AUTO_REVIEWER_ENCRYPTION_KEY is required"
                in str(screen.query_one("#settings-list").render())
            )
            value_input.value = "replacement-key"
            await pilot.press("ctrl+s")
            assert (
                "PR_AUTO_REVIEWER_ENCRYPTION_KEY",
                "replacement-key",
            ) in settings.writes
            assert "replacement-key" not in str(screen.render())

    @pytest.mark.asyncio
    async def test_general_settings_clears_value_when_no_setting_is_available(
        self,
    ) -> None:
        snapshot = DaemonStatusSnapshot(
            runtime_status=None,
            daemon_alive=False,
            allowed_repositories=(),
            capabilities=(),
        )
        settings = FakeSettings()
        settings.snapshot_value = SettingsSnapshot(values=(), secret_names=())

        async with StatusDashboard(
            lambda: snapshot, settings=settings
        ).run_test() as pilot:
            await pilot.press("e")
            await pilot.press("g")
            screen = pilot.app.screen
            assert isinstance(screen, GeneralSettingsScreen)
            assert screen.query_one("#setting-value", Input).value == ""

    @pytest.mark.asyncio
    async def test_global_credentials_form_saves_without_rendering_token(self) -> None:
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
            await pilot.press("c")
            screen = pilot.app.screen
            assert isinstance(screen, GlobalCredentialsScreen)
            assert screen.query_one("KeyHintBar")
            assert screen.children.index(screen.query_one("#title")) == 0
            screen.query_one("#token").value = "global-secret"
            await pilot.press("ctrl+s")
            assert settings.global_credentials == [
                ("github", "manager", "global-secret")
            ]
            assert "global-secret" not in str(screen.render())

    @pytest.mark.asyncio
    async def test_global_credentials_reports_missing_encryption_configuration(
        self,
    ) -> None:
        snapshot = DaemonStatusSnapshot(
            runtime_status=None,
            daemon_alive=False,
            allowed_repositories=(),
            capabilities=(),
        )
        settings = FakeSettings()
        settings.global_error = "PR_AUTO_REVIEWER_ENCRYPTION_KEY is required"

        async with StatusDashboard(
            lambda: snapshot, settings=settings
        ).run_test() as pilot:
            await pilot.press("e")
            await pilot.press("c")
            screen = pilot.app.screen
            assert isinstance(screen, GlobalCredentialsScreen)
            await pilot.press("ctrl+s")
            error = screen.query_one("#error").render()
            assert "Credential error" in str(error)
            assert "ENCRYPTION_KEY is required" in str(error)

    @pytest.mark.asyncio
    async def test_repository_credentials_keep_roles_independently_optional(
        self,
    ) -> None:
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
            await pilot.press("r")
            screen = pilot.app.screen
            assert isinstance(screen, RepositoryCredentialsScreen)
            assert screen.query_one("KeyHintBar")
            assert screen.children.index(screen.query_one("#title")) == 0
            screen.query_one("#repository").value = "acme/widget"
            screen.query_one("#manager-token").value = "manager-secret"
            await pilot.press("ctrl+s")
            assert settings.repository_credentials == [
                ("github:acme/widget", "manager-secret", "")
            ]
            assert "manager-secret" not in str(screen.render())

    @pytest.mark.asyncio
    async def test_repository_management_shows_credential_error_details(self) -> None:
        snapshot = DaemonStatusSnapshot(
            runtime_status=None,
            daemon_alive=False,
            allowed_repositories=(),
            capabilities=(),
        )
        settings = FakeSettings()
        settings.repository_statuses = (
            RepositoryCredentialStatus(
                "forgejo:owner/repo",
                "error",
                "error",
                manager_error="encryption key is invalid",
                reviewer_error="secret storage unavailable",
            ),
        )

        async with StatusDashboard(
            lambda: snapshot, settings=settings
        ).run_test() as pilot:
            await pilot.press("g")
            await pilot.press("m")
            screen = pilot.app.screen
            assert isinstance(screen, RepositoryManagementScreen)
            assert screen.query_one("KeyHintBar")
            assert not screen.query(Button)
            rendered = str(screen.query_one("#repository-list").render())
            assert "manager: error — encryption key is invalid" in rendered
            assert "reviewer: error — secret storage unavailable" in rendered

    @pytest.mark.asyncio
    async def test_remove_repository_opens_selection_screen(self) -> None:
        snapshot = DaemonStatusSnapshot(
            runtime_status=None,
            daemon_alive=False,
            allowed_repositories=(),
            capabilities=(),
        )
        settings = FakeSettings()
        settings.repositories = ["forgejo:owner/repo", "github:acme/widget"]

        async with StatusDashboard(
            lambda: snapshot, settings=settings
        ).run_test() as pilot:
            await pilot.press("g")
            await pilot.press("m")
            await pilot.press("ctrl+x")
            screen = pilot.app.screen
            assert isinstance(screen, RepositoryRemovalScreen)
            assert screen.query_one("KeyHintBar")
            repository = screen.query_one("#repository", Select)
            assert repository.value == "forgejo:owner/repo"
            repository.value = "github:acme/widget"

            await pilot.press("ctrl+x")

            assert settings.repositories == ["forgejo:owner/repo"]
            assert "Removed github:acme/widget" in str(
                screen.query_one("#status").render()
            )

    @pytest.mark.asyncio
    async def test_navigation_mode_change_updates_existing_and_future_screens(
        self,
    ) -> None:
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
            general = pilot.app.screen
            assert isinstance(general, GeneralSettingsScreen)

            setting_value = general.query_one("#setting-value", NavigationInput)
            assert setting_value.navigation_mode is NavigationMode.ARROWS

            general.query_one("#navigation-mode", Select).value = "vim"
            await pilot.pause()

            assert setting_value.navigation_mode is NavigationMode.VIM
            await pilot.press("backspace")
            await pilot.press("c")
            global_credentials = pilot.app.screen
            assert isinstance(global_credentials, GlobalCredentialsScreen)
            assert (
                global_credentials.query_one("#token", NavigationInput).navigation_mode
                is NavigationMode.VIM
            )

    @pytest.mark.asyncio
    async def test_vim_navigation_reaches_controls_on_each_settings_screen(
        self,
    ) -> None:
        snapshot = DaemonStatusSnapshot(
            runtime_status=None,
            daemon_alive=False,
            allowed_repositories=(),
            capabilities=(),
        )

        settings = FakeSettings()
        settings.repositories = ["forgejo:owner/repo"]

        async with StatusDashboard(
            lambda: snapshot,
            settings=settings,
            navigation_mode=NavigationMode.VIM,
        ).run_test() as pilot:
            await pilot.press("e")
            await pilot.press("g")
            general = pilot.app.screen
            first = general.query_one("#navigation-mode")
            second = general.query_one("#setting-key")
            first.focus()
            await pilot.press("j")
            assert pilot.app.focused is second
            await pilot.press("backspace")

            await pilot.press("c")
            global_credentials = pilot.app.screen
            first = global_credentials.query_one("#platform")
            second = global_credentials.query_one("#role")
            first.focus()
            await pilot.press("j")
            assert pilot.app.focused is second
            await pilot.press("backspace")

            await pilot.press("r")
            repository_credentials = pilot.app.screen
            first = repository_credentials.query_one("#platform")
            second = repository_credentials.query_one("#repository")
            first.focus()
            await pilot.press("j")
            assert pilot.app.focused is second
            await pilot.press("backspace")

            await pilot.press("backspace")
            await pilot.press("g")
            await pilot.press("m")
            repository_management = pilot.app.screen
            first = repository_management.query_one("#platform")
            second = repository_management.query_one("#repository")
            first.focus()
            await pilot.press("j")
            assert pilot.app.focused is second
            await pilot.press("ctrl+x")
            removal = pilot.app.screen
            first = removal.query_one("#repository")
            first.focus()
            assert pilot.app.focused is first
            assert not removal.query(Button)
