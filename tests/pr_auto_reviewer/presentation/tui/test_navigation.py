from typing import cast

import pytest
from textual.app import App, ComposeResult

from pr_auto_reviewer.presentation.tui.components.navigation import (
    NavigationInput,
    NavigationMode,
    NavigationScreen,
    NavigationSelect,
)


class NavigationTestApp(App[None]):
    def __init__(self, mode: NavigationMode) -> None:
        super().__init__()
        self.mode = mode

    def compose(self) -> ComposeResult:
        yield NavigationInput(value="abcd", mode=self.mode, id="input")
        yield NavigationInput(value="efgh", mode=self.mode, id="second")


class GlobalNavigationScreen(NavigationScreen):
    """Provide a nested screen for global input precedence tests."""

    def compose(self) -> ComposeResult:
        yield NavigationInput(value="abc", mode=NavigationMode.VIM, id="input")


class GlobalNavigationApp(App[None]):
    """Capture global keys forwarded by a nested navigation screen."""

    def __init__(self) -> None:
        super().__init__()
        self.keys: list[str] = []

    def on_mount(self) -> None:
        self.push_screen(GlobalNavigationScreen(NavigationMode.VIM))

    def on_key(self, event) -> bool:
        self.keys.append(event.key)
        event.stop()
        event.prevent_default()
        return True


class NavigationSelectTestApp(App[None]):
    COMMAND_PALETTE_BINDING = "ctrl+shift+p"

    def __init__(self, mode: NavigationMode) -> None:
        super().__init__()
        self.mode = mode

    def compose(self) -> ComposeResult:
        yield NavigationSelect(
            [("GitHub", "github"), ("Forgejo", "forgejo")],
            value="github",
            mode=self.mode,
            id="select",
        )
        yield NavigationInput(value="", mode=self.mode, id="input")
        yield NavigationInput(value="", mode=self.mode, id="second")


class TestNavigationInput:
    @pytest.mark.asyncio
    async def test_vim_uses_hjkl_in_normal_mode_and_i_for_insert(self) -> None:
        async with NavigationTestApp(NavigationMode.VIM).run_test() as pilot:
            input_widget = pilot.app.query_one("#input", NavigationInput)
            input_widget.focus()
            input_widget.cursor_position = 2

            await pilot.press("h")
            assert input_widget.cursor_position == 1
            await pilot.press("i")
            await pilot.press("x")
            assert input_widget.value == "axbcd"
            await pilot.press("escape")
            await pilot.press("right")
            assert input_widget.cursor_position == 2

    @pytest.mark.asyncio
    async def test_emacs_supports_control_character_and_arrow_motions(self) -> None:
        async with NavigationTestApp(NavigationMode.EMACS).run_test() as pilot:
            input_widget = pilot.app.query_one("#input", NavigationInput)
            input_widget.focus()
            input_widget.cursor_position = 2

            await pilot.press("ctrl+b")
            assert input_widget.cursor_position == 1
            await pilot.press("ctrl+f")
            assert input_widget.cursor_position == 2
            await pilot.press("left")
            assert input_widget.cursor_position == 1

    @pytest.mark.asyncio
    @pytest.mark.asyncio
    async def test_arrows_mode_keeps_standard_input_behavior(self) -> None:
        async with NavigationTestApp(NavigationMode.ARROWS).run_test() as pilot:
            input_widget = pilot.app.query_one("#input", NavigationInput)
            input_widget.focus()
            input_widget.cursor_position = 2

            await pilot.press("left")
            assert input_widget.cursor_position == 1
            await pilot.press("h")
            assert input_widget.value == "ahbcd"

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("mode", "next_key", "previous_key"),
        (
            (NavigationMode.VIM, "j", "k"),
            (NavigationMode.EMACS, "ctrl+n", "ctrl+p"),
        ),
    )
    async def test_select_navigation_keys_move_between_controls(
        self,
        mode: NavigationMode,
        next_key: str,
        previous_key: str,
    ) -> None:
        async with NavigationSelectTestApp(mode).run_test() as pilot:
            select = pilot.app.query_one("#select", NavigationSelect)
            input_widget = pilot.app.query_one("#input", NavigationInput)
            select.focus()

            await pilot.press(next_key)
            assert pilot.app.focused is input_widget
            await pilot.press(previous_key)
            assert pilot.app.focused is select

    @pytest.mark.asyncio
    async def test_select_keeps_type_to_search_in_navigation_mode(self) -> None:
        async with NavigationSelectTestApp(NavigationMode.VIM).run_test() as pilot:
            select = pilot.app.query_one("#select", NavigationSelect)
            select.focus()

            await pilot.press("enter")
            await pilot.press("f")
            await pilot.press("enter")

            assert select.value == "forgejo"


@pytest.mark.asyncio
async def test_vim_normal_global_keys_bypass_focused_input() -> None:
    async with GlobalNavigationApp().run_test() as pilot:
        input_widget = pilot.app.screen.query_one("#input", NavigationInput)
        input_widget.focus()

        await pilot.press("q")
        await pilot.press("?")
        await pilot.press("backspace")

        app = cast(GlobalNavigationApp, pilot.app)
        assert app.keys == ["q", "question_mark", "backspace"]
        assert input_widget.value == "abc"
