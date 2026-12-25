from collections.abc import Callable

import pytest
from textual.app import App, ComposeResult
from textual.widgets import RichLog, Static

from pr_auto_reviewer.presentation.tui.log_screen import LogScreen
from pr_auto_reviewer.presentation.tui.navigation import NavigationMode
from pr_auto_reviewer.presentation.tui.theme import TuiTheme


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
        assert not screen.query("Button")
        assert isinstance(screen.query_one("#logs", RichLog), RichLog)
        assert (
            "INFO daemon ready"
            in screen.query_one("#logs", RichLog).render_line(0).text
        )
        assert str(screen.styles.background) == "Color(1, 2, 3)"

        await pilot.press("escape")
        assert len(pilot.app.screen_stack) == 1
        assert pilot.app.query_one("#root", Static)


@pytest.mark.asyncio
async def test_log_screen_scrolls_with_navigation_keys() -> None:
    raw_log = "\n".join(f"line {index}" for index in range(80))
    screen = LogScreen(lambda: raw_log, NavigationMode.VIM)

    async with LogApp(lambda: raw_log, screen).run_test() as pilot:
        log = screen.query_one("#logs", RichLog)
        initial_scroll = log.scroll_y
        await pilot.press("j")

        assert log.scroll_y > initial_scroll


@pytest.mark.asyncio
async def test_log_screen_renders_raw_markup_like_log_text() -> None:
    raw_log = '[{"role": "user", "content": "ConversationMessage(role=\\"user\\")"}]'
    screen = LogScreen(lambda: raw_log)

    async with LogApp(lambda: raw_log, screen).run_test():
        rendered = screen.query_one("#logs", RichLog).render_line(0).text

    assert raw_log in rendered


@pytest.mark.asyncio
async def test_log_screen_renders_provider_errors() -> None:
    screen = LogScreen(lambda: (_ for _ in ()).throw(OSError("journal unavailable")))

    async with LogApp(lambda: "", screen).run_test():
        assert "journal unavailable" in str(screen.query_one("#error", Static).render())
