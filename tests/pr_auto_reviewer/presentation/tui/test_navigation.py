from typing import cast

import pytest
from textual.app import App, ComposeResult
from textual.widgets import Button

from pr_auto_reviewer.presentation.tui.navigation import (
    NavigationContainer,
    NavigationFocusTraversal,
    NavigationInput,
    NavigationMode,
    NavigationOrientation,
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


class OrientationNavigationScreen(NavigationScreen):
    def compose(self) -> ComposeResult:
        with NavigationContainer(
            orientation=NavigationOrientation.HORIZONTAL,
            id="horizontal",
        ):
            yield Button("One", id="one")
            yield Button("Two", id="two")
            yield Button("Three", id="three")
        with NavigationContainer(
            orientation=NavigationOrientation.VERTICAL,
            id="vertical",
        ):
            yield Button("Four", id="four")
            yield Button("Five", id="five")


class OrientationNavigationApp(App[None]):
    def __init__(self, mode: NavigationMode = NavigationMode.VIM) -> None:
        super().__init__()
        self.mode = mode

    def on_mount(self) -> None:
        self.push_screen(OrientationNavigationScreen(self.mode))

    def on_key(self, event) -> None:
        focused = self.screen.focused
        movement = NavigationFocusTraversal.movement_for_key(self.mode, event.key)
        if focused is not None and movement is not None:
            orientation, forward = movement
            if NavigationFocusTraversal.move(focused, orientation, forward):
                event.stop()
                event.prevent_default()


@pytest.mark.parametrize(
    ("mode", "key", "expected"),
    (
        (
            NavigationMode.EMACS,
            "ctrl+f",
            (NavigationOrientation.HORIZONTAL, True),
        ),
        (
            NavigationMode.EMACS,
            "ctrl+b",
            (NavigationOrientation.HORIZONTAL, False),
        ),
        (NavigationMode.EMACS, "ctrl+n", (NavigationOrientation.VERTICAL, True)),
        (NavigationMode.EMACS, "ctrl+p", (NavigationOrientation.VERTICAL, False)),
    ),
)
def test_navigation_modes_bind_emacs_directional_keys(
    mode: NavigationMode,
    key: str,
    expected: tuple[NavigationOrientation, bool],
) -> None:
    assert NavigationFocusTraversal.movement_for_key(mode, key) == expected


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
    async def test_emacs_vertical_control_keys_move_between_inputs(self) -> None:
        async with NavigationSelectTestApp(NavigationMode.EMACS).run_test() as pilot:
            input_widget = pilot.app.query_one("#input", NavigationInput)
            second_input = pilot.app.query_one("#second", NavigationInput)
            input_widget.focus()

            await pilot.press("ctrl+n")
            assert pilot.app.focused is second_input
            await pilot.press("ctrl+p")
            assert pilot.app.focused is input_widget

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
    async def test_emacs_control_keys_move_horizontally_between_buttons(self) -> None:
        async with OrientationNavigationApp(NavigationMode.EMACS).run_test() as pilot:
            first = pilot.app.screen.query_one("#one", Button)
            second = pilot.app.screen.query_one("#two", Button)

            first.focus()
            await pilot.press("ctrl+f")
            assert pilot.app.focused is second
            await pilot.press("ctrl+b")
            assert pilot.app.focused is first

    @pytest.mark.asyncio
    async def test_orientation_selects_vim_keys_and_bubbles_at_edges(self) -> None:
        async with OrientationNavigationApp().run_test() as pilot:
            first = pilot.app.screen.query_one("#one", Button)
            second = pilot.app.screen.query_one("#two", Button)
            third = pilot.app.screen.query_one("#three", Button)
            fourth = pilot.app.screen.query_one("#four", Button)

            first.focus()
            await pilot.press("l")
            assert pilot.app.focused is second
            await pilot.press("l")
            assert pilot.app.focused is third
            await pilot.press("j")
            assert pilot.app.focused is fourth
            await pilot.press("k")
            assert pilot.app.focused is third

    @pytest.mark.asyncio
    @pytest.mark.asyncio
    async def test_emacs_uses_arrow_orientation_movement(self) -> None:
        async with OrientationNavigationApp(NavigationMode.EMACS).run_test() as pilot:
            first = pilot.app.screen.query_one("#one", Button)
            second = pilot.app.screen.query_one("#two", Button)
            fourth = pilot.app.screen.query_one("#four", Button)

            first.focus()
            await pilot.press("right")
            assert pilot.app.focused is second
            await pilot.press("down")
            assert pilot.app.focused is fourth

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
