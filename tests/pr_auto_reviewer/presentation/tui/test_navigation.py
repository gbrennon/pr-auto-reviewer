from typing import cast

import pytest
from textual.app import App, ComposeResult
from textual.widgets import Static

from pr_auto_reviewer.presentation.tui.navigation import (
    NavigationButton,
    NavigationInput,
    NavigationMode,
    NavigationScreen,
    NavigationScroll,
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


class NavigationScrollTestApp(App[None]):
    COMMAND_PALETTE_BINDING = "ctrl+shift+p"
    def __init__(self, mode: NavigationMode) -> None:
        super().__init__()
        self.mode = mode

    def compose(self) -> ComposeResult:
        with NavigationScroll(mode=self.mode, id="scroll"):
            yield Static("\n".join(f"line {index}" for index in range(30)))
        yield NavigationButton("Next", mode=self.mode, id="next")


class NavigationScrollScreen(NavigationScreen):
    def compose(self) -> ComposeResult:
        with NavigationScroll(id="scroll", mode=self._navigation_mode):
            yield Static("\n".join(f"line {index}" for index in range(30)))


class NavigationScrollScreenApp(App[None]):
    def on_mount(self) -> None:
        self.push_screen(NavigationScrollScreen(NavigationMode.ARROWS))

    def compose(self) -> ComposeResult:
        yield Static("root")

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


class TestNavigationScroll:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("mode", "next_key", "previous_key"),
        (
            (NavigationMode.VIM, "j", "k"),
            (NavigationMode.EMACS, "ctrl+n", "ctrl+p"),
        ),
    )
    async def test_navigation_keys_scroll_when_focused(
        self,
        mode: NavigationMode,
        next_key: str,
        previous_key: str,
    ) -> None:
        async with NavigationScrollTestApp(mode).run_test(size=(30, 8)) as pilot:
            scroll = pilot.app.query_one("#scroll", NavigationScroll)
            scroll.focus()
            await pilot.pause()
            initial = scroll.scroll_target_y

            await pilot.press("enter")
            assert scroll.is_navigation_active

            await pilot.press(next_key)
            await pilot.pause()
            assert scroll.scroll_target_y > initial
            scrolled = scroll.scroll_target_y

            await pilot.press(previous_key)
            await pilot.pause()
            assert scroll.scroll_target_y < scrolled

            await pilot.press("escape")
            assert not scroll.is_navigation_active
            assert pilot.app.focused is scroll

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("mode", "next_key", "previous_key"),
        (
            (NavigationMode.VIM, "j", "k"),
            (NavigationMode.EMACS, "ctrl+n", "ctrl+p"),
        ),
    )
    async def test_navigation_keys_move_focus_until_entered(
        self,
        mode: NavigationMode,
        next_key: str,
        previous_key: str,
    ) -> None:
        async with NavigationScrollTestApp(mode).run_test(size=(30, 8)) as pilot:
            scroll = pilot.app.query_one("#scroll", NavigationScroll)
            next_button = pilot.app.query_one("#next", NavigationButton)
            scroll.focus()
            await pilot.pause()

            await pilot.press(next_key)
            assert pilot.app.focused is next_button
            assert scroll.scroll_target_y == 0
            scroll.focus()
            await pilot.pause()
            await pilot.press("enter")
            assert scroll.is_navigation_active
            await pilot.press("escape")
            assert pilot.app.focused is scroll
            assert not scroll.is_navigation_active

    @pytest.mark.asyncio
    async def test_arrow_mode_preserves_native_scroll_keys(self) -> None:
        async with NavigationScrollTestApp(NavigationMode.ARROWS).run_test(
            size=(30, 8)
        ) as pilot:
            scroll = pilot.app.query_one("#scroll", NavigationScroll)
            scroll.focus()
            await pilot.pause()
            initial = scroll.scroll_target_y

            await pilot.press("j")
            await pilot.pause()
            assert scroll.scroll_target_y == initial

            await pilot.press("down")
            await pilot.pause()
            assert scroll.scroll_target_y > initial

    @pytest.mark.asyncio
    async def test_screen_propagates_navigation_mode_to_scroll(self) -> None:
        async with NavigationScrollScreenApp().run_test(size=(30, 8)) as pilot:
            screen = pilot.app.screen
            scroll = screen.query_one("#scroll", NavigationScroll)

            screen.set_navigation_mode(NavigationMode.VIM)

            assert scroll.navigation_mode is NavigationMode.VIM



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
