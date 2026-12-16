from collections.abc import Callable

import pytest
from textual.app import App, ComposeResult
from textual.containers import Horizontal
from textual.widgets import Button, Static

from pr_auto_reviewer.presentation.tui.components.navigation import (
    NavigationButton,
    NavigationMode,
)
from pr_auto_reviewer.presentation.tui.components.theme import TuiTheme
from pr_auto_reviewer.presentation.tui.screens.log_screen import LogScreen


class LogApp(App[None]):
    def __init__(self, provider: Callable[[], str], screen: LogScreen) -> None:
        super().__init__()
        self._provider = provider
        self._screen = screen

    def compose(self) -> ComposeResult:
        yield Static("root", id="root")

    def on_mount(self) -> None:
        self.push_screen(self._screen)


@pytest.mark.asyncio
async def test_log_screen_uses_injected_theme_and_keyboard_back() -> None:
    theme = TuiTheme(screen="#010203", panel="#030405", border="#050607")
    screen = LogScreen(lambda: "INFO daemon ready", NavigationMode.VIM, theme)

    async with LogApp(lambda: "INFO daemon ready", screen).run_test() as pilot:
        action_row = screen.query_one(".button-row", Horizontal)
        assert next(iter(screen.children)) is action_row
        assert [button.id for button in action_row.query(Button)] == [
            "refresh-logs",
            "back",
        ]
        refresh = screen.query_one("#refresh-logs", NavigationButton)
        assert isinstance(refresh, NavigationButton)
        assert "INFO daemon ready" in str(screen.query_one("#logs").render())
        assert str(screen.styles.background) == "Color(1, 2, 3)"

        back = screen.query_one("#back", NavigationButton)
        back.focus()
        await pilot.press("enter")
        assert len(pilot.app.screen_stack) == 1
        assert pilot.app.query_one("#root", Static)

@pytest.mark.asyncio
async def test_log_screen_renders_raw_markup_like_log_text() -> None:
    raw_log = (
        '[{"role": "user", '
        '"content": "ConversationMessage(role=\\"user\\")"}]'
    )
    screen = LogScreen(lambda: raw_log)

    async with LogApp(lambda: raw_log, screen).run_test():
        rendered = str(screen.query_one("#logs").render())

    assert raw_log in rendered



@pytest.mark.asyncio
async def test_log_screen_renders_provider_errors() -> None:
    screen = LogScreen(lambda: (_ for _ in ()).throw(OSError("journal unavailable")))

    async with LogApp(lambda: "", screen).run_test():
        assert "journal unavailable" in str(screen.query_one("#error").render())
