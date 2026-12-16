from __future__ import annotations

from typing import cast

import pytest
from textual.app import App, ComposeResult
from textual.containers import Horizontal
from textual.events import Key
from textual.widgets import Button

from pr_auto_reviewer.application.dtos.responses.daemon_status_snapshot import (
    DaemonStatusSnapshot,
)
from pr_auto_reviewer.presentation.tui.components.navigation import (
    NavigationInput,
    NavigationMode,
)
from pr_auto_reviewer.presentation.tui.screens.active_review_screen import (
    ActiveReviewScreen,
)
from pr_auto_reviewer.presentation.tui.screens.navigation_help_screen import (
    NavigationHelpScreen,
)
from pr_auto_reviewer.presentation.tui.screens.quit_confirmation_screen import (
    QuitConfirmationScreen,
)
from pr_auto_reviewer.presentation.tui.screens.repositories_screen import (
    RepositoriesScreen,
)
from pr_auto_reviewer.presentation.tui.screens.status_dashboard import StatusDashboard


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
            ("Arrow keys: Move focus", "Escape: Back", "Ctrl-Q: Quit", "?: Help"),
        ),
        (
            NavigationMode.VIM,
            (
                "h/j/k/l: Move focus and cursor",
                "i: Enter insert mode",
                "Escape: Return to normal mode",
                "Backspace: Back",
                "q: Quit",
                "?: Help",
            ),
        ),
        (
            NavigationMode.EMACS,
            (
                "Ctrl-B/F: Move cursor",
                "Ctrl-N/P: Move focus",
                "Ctrl-G: Back",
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
        await pilot.pause()
        cancel = pilot.app.screen.query_one("#quit-cancel", Button)
        assert cancel.parent is not None
        assert isinstance(cancel.parent, Horizontal)
        action_row = cancel.parent
        assert next(iter(action_row.parent.children)) is action_row
        assert [button.id for button in action_row.query(Button)] == [
            "quit-cancel",
            "quit-confirm",
        ]
        if mode is NavigationMode.VIM:
            cancel = pilot.app.screen.query_one("#quit-cancel")
            quit_button = pilot.app.screen.query_one("#quit-confirm")
            assert pilot.app.focused is cancel
            await pilot.press("j")
            assert pilot.app.focused is quit_button
            await pilot.press("k")
            assert pilot.app.focused is cancel
        await pilot.press("escape")
        assert pilot.app.screen is base_screen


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
