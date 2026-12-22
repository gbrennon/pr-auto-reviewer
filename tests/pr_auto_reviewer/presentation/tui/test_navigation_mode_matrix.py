from __future__ import annotations

from typing import cast

import pytest
from textual.app import App, ComposeResult
from textual.events import Key

from pr_auto_reviewer.application.dtos.responses.daemon_status_snapshot import (
    DaemonStatusSnapshot,
)
from pr_auto_reviewer.presentation.tui.active_review_screen import ActiveReviewScreen
from pr_auto_reviewer.presentation.tui.navigation import (
    NavigationInput,
    NavigationMode,
)
from pr_auto_reviewer.presentation.tui.navigation_help_screen import (
    NavigationHelpScreen,
)
from pr_auto_reviewer.presentation.tui.quit_confirmation_screen import (
    QuitConfirmationScreen,
)
from pr_auto_reviewer.presentation.tui.repositories_screen import RepositoriesScreen
from pr_auto_reviewer.presentation.tui.status_dashboard import StatusDashboard


class VimInputApp(App[None]):
    """Host a Vim input for insert-mode precedence tests."""

    def compose(self) -> ComposeResult:
        yield NavigationInput(mode=NavigationMode.VIM, id="input")

    def on_mount(self) -> None:
        self.query_one("#input", NavigationInput).value = "seed"


@pytest.fixture
def snapshot() -> DaemonStatusSnapshot:
    return DaemonStatusSnapshot(
        runtime_status=None,
        daemon_alive=False,
        allowed_repositories=(),
        capabilities=(),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("mode", "help_entries"),
    (
        (
            NavigationMode.ARROWS,
            (
                "Left/Right: Move within horizontal groups",
                "Up/Down: Move within vertical groups",
                "Escape: Back or dismiss modal",
                "Ctrl-Q: Quit",
                "?: Help",
            ),
        ),
        (
            NavigationMode.VIM,
            (
                "h/l: Move within horizontal groups",
                "j/k: Move within vertical groups",
                "i: Enter insert mode",
                "Escape: Return to normal mode",
                "Backspace: Back or dismiss modal",
                "q: Quit",
                "?: Help",
            ),
        ),
        (
            NavigationMode.EMACS,
            (
                "Left/Right: Move within horizontal groups",
                "Up/Down: Move within vertical groups",
                "Ctrl-F/B: Move right/left within horizontal groups",
                "Ctrl-N/P: Move down/up within vertical groups",
                "Ctrl-G: Back or dismiss modal",
                "Ctrl-X Ctrl-C: Quit",
                "?: Help",
            ),
        ),
    ),
)
async def test_help_screen_matches_active_navigation_mode(
    snapshot: DaemonStatusSnapshot,
    mode: NavigationMode,
    help_entries: tuple[str, ...],
) -> None:
    async with StatusDashboard(
        lambda: snapshot, navigation_mode=mode
    ).run_test() as pilot:
        await pilot.press("?")

        assert isinstance(pilot.app.screen, NavigationHelpScreen)
        help_text = str(pilot.app.screen.query_one("#help-bindings").render())
        assert all(entry in help_text for entry in help_entries)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("mode", "back_key"),
    (
        (NavigationMode.ARROWS, "escape"),
        (NavigationMode.VIM, "backspace"),
        (NavigationMode.EMACS, "ctrl+g"),
    ),
)
async def test_help_modal_back_key_dismisses_without_popping_underlying_screen(
    snapshot: DaemonStatusSnapshot,
    mode: NavigationMode,
    back_key: str,
) -> None:
    async with StatusDashboard(
        lambda: snapshot, navigation_mode=mode
    ).run_test() as pilot:
        await pilot.press("i")
        underlying = pilot.app.screen
        await pilot.press("?")

        assert isinstance(pilot.app.screen, NavigationHelpScreen)
        await pilot.press(back_key)
        assert pilot.app.screen is underlying


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("mode", "back_key"),
    (
        (NavigationMode.ARROWS, "escape"),
        (NavigationMode.VIM, "backspace"),
        (NavigationMode.EMACS, "ctrl+g"),
    ),
)
async def test_back_binding_returns_from_nested_screen(
    snapshot: DaemonStatusSnapshot,
    mode: NavigationMode,
    back_key: str,
) -> None:
    async with StatusDashboard(
        lambda: snapshot, navigation_mode=mode
    ).run_test() as pilot:
        base_screen = pilot.app.screen
        await pilot.press("i")
        assert isinstance(pilot.app.screen, ActiveReviewScreen)

        await pilot.press(back_key)

        assert pilot.app.screen is base_screen


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("mode", "quit_keys"),
    (
        (NavigationMode.ARROWS, ("ctrl+q",)),
        (NavigationMode.VIM, ("q",)),
        (NavigationMode.EMACS, ("ctrl+x", "ctrl+c")),
    ),
)
async def test_quit_bindings_open_confirmation_in_every_mode(
    snapshot: DaemonStatusSnapshot,
    mode: NavigationMode,
    quit_keys: tuple[str, ...],
) -> None:
    async with StatusDashboard(
        lambda: snapshot, navigation_mode=mode
    ).run_test() as pilot:
        base_screen = pilot.app.screen
        if mode is NavigationMode.ARROWS:
            cast(StatusDashboard, pilot.app).on_key(Key("ctrl+q", None))
        else:
            for key in quit_keys:
                await pilot.press(key)

        assert isinstance(pilot.app.screen, QuitConfirmationScreen)
        if mode is NavigationMode.VIM:
            cancel = pilot.app.screen.query_one("#quit-cancel")
            quit_button = pilot.app.screen.query_one("#quit-confirm")
            assert pilot.app.focused is cancel
            await pilot.press("l")
            assert pilot.app.focused is quit_button
            await pilot.press("h")
            assert pilot.app.focused is cancel
        await pilot.press("escape")
        assert pilot.app.screen is base_screen


@pytest.mark.asyncio
async def test_emacs_quit_prefix_expires_before_ctrl_c(
    snapshot: DaemonStatusSnapshot,
) -> None:
    async with StatusDashboard(
        lambda: snapshot, navigation_mode=NavigationMode.EMACS
    ).run_test() as pilot:
        await pilot.press("ctrl+x")
        await pilot.pause(1.1)
        await pilot.press("ctrl+c")

        assert not isinstance(pilot.app.screen, QuitConfirmationScreen)


@pytest.mark.asyncio
async def test_vim_insert_mode_keeps_text_keys_and_escape_returns_to_normal_mode() -> (
    None
):
    async with VimInputApp().run_test() as pilot:
        input_widget = pilot.app.query_one("#input", NavigationInput)
        input_widget.focus()
        await pilot.press("x")
        await pilot.press("7")
        assert input_widget.value == "seed"
        await pilot.press("i")
        await pilot.press("q")
        await pilot.press("?")

        assert input_widget.value == "seedq?"
        await pilot.press("escape")
        assert not input_widget.is_vim_insert_mode
        assert input_widget.value == "seedq?"


@pytest.mark.asyncio
async def test_vim_repositories_filter_requires_insert_mode(
    snapshot: DaemonStatusSnapshot,
) -> None:
    async with StatusDashboard(
        lambda: snapshot, navigation_mode=NavigationMode.VIM
    ).run_test() as pilot:
        base_screen = pilot.app.screen
        await pilot.press("g")
        assert isinstance(pilot.app.screen, RepositoriesScreen)
        filter_input = pilot.app.screen.query_one("#repository-filter", NavigationInput)
        filter_input.focus()
        await pilot.press("x")
        await pilot.press("7")
        assert filter_input.value == ""
        await pilot.press("backspace")
        assert pilot.app.screen is base_screen

        await pilot.press("g")
        assert isinstance(pilot.app.screen, RepositoriesScreen)
        filter_input = pilot.app.screen.query_one("#repository-filter", NavigationInput)
        filter_input.focus()
        await pilot.press("i")
        await pilot.press("x")
        await pilot.press("7")
        await pilot.press("backspace")
        assert filter_input.value == "x"
        assert isinstance(pilot.app.screen, RepositoriesScreen)
        await pilot.press("escape")
        await pilot.press("backspace")
        assert pilot.app.screen is base_screen
