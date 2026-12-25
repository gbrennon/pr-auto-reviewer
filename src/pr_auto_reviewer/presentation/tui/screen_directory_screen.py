from __future__ import annotations

from collections.abc import Callable
from typing import ClassVar

from textual.app import ComposeResult
from textual.binding import Binding
from textual.widgets import Select, Static

from pr_auto_reviewer.presentation.tui.key_hint_bar import KeyHintBar
from pr_auto_reviewer.presentation.tui.navigation import (
    NavigationMode,
    NavigationScreen,
    NavigationSelect,
)


class ScreenDirectoryScreen(NavigationScreen):
    """Navigate nested TUI screens using the CLI's command groups."""

    CSS = """
    Screen { layout: vertical; overflow-y: auto; }
    #screen-directory-title, #screen-directory-help { margin: 1; }
    #screen-group, #screen-entry { margin: 0 1; }
    """
    BINDINGS: ClassVar[list[Binding]] = [
        Binding("escape", "back", "Back", priority=True),
    ]
    _GROUPS = (
        ("repo", "Repositories", (("repositories", "Repositories"),)),
        ("review", "Reviews", (("active-review", "Active review"),)),
        ("config", "Configuration", (("settings", "Settings"),)),
        ("daemon", "Daemon", (("logs", "Service logs"),)),
    )

    def __init__(
        self,
        open_screen: Callable[[str], None],
        navigation_mode: NavigationMode,
    ) -> None:
        super().__init__(navigation_mode)
        self._open_screen = open_screen

    def compose(self) -> ComposeResult:
        yield Static("Screens", id="screen-directory-title")
        yield Static(
            "Choose a CLI group, then choose the screen to open.",
            id="screen-directory-help",
        )
        yield NavigationSelect([], id="screen-group", mode=self._navigation_mode)
        yield NavigationSelect([], id="screen-entry", mode=self._navigation_mode)
        yield KeyHintBar(self._navigation_mode, (("escape", "Back"),))

    def on_mount(self) -> None:
        group_select = self.query_one("#screen-group", NavigationSelect)
        group_select.set_options([(label, key) for key, label, _ in self._GROUPS])

    def on_select_changed(self, event: NavigationSelect.Changed) -> None:
        if event.value is Select.BLANK or str(event.value) == "Select.NULL":
            return
        if event.select.id == "screen-group":
            group = next(
                group for group in self._GROUPS if group[0] == str(event.value)
            )
            self._set_entries(group[2])
            return
        if event.select.id == "screen-entry":
            self._open_screen(str(event.value))

    def _set_entries(self, entries: tuple[tuple[str, str], ...]) -> None:
        selector = self.query_one("#screen-entry", NavigationSelect)
        selector.set_options([(label, key) for key, label in entries])
