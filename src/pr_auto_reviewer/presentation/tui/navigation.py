from __future__ import annotations

from enum import StrEnum
from typing import Protocol, cast

from textual.containers import VerticalScroll
from textual.events import Key
from textual.screen import Screen
from textual.widgets import Button, Input, Select


class NavigationEventHandler(Protocol):
    """Handle global navigation events for nested screens."""

    def on_key(self, event: Key) -> bool: ...


class NavigationMode(StrEnum):
    """Keyboard navigation modes supported by the dashboard inputs."""

    ARROWS = "arrows"
    VIM = "vim"
    EMACS = "emacs"

    @classmethod
    def parse(cls, value: str | None) -> NavigationMode:
        """Parse a configured mode, defaulting to conventional arrow keys."""
        normalized = (value or cls.ARROWS).strip().lower()
        try:
            return cls(normalized)
        except ValueError:
            return cls.ARROWS


class NavigationInput(Input):
    """Text input with explicit dashboard navigation semantics."""

    def __init__(
        self,
        *args: object,
        mode: NavigationMode = NavigationMode.ARROWS,
        **kwargs: object,
    ) -> None:
        super().__init__(*args, **kwargs)
        self._navigation_mode = mode
        self._vim_insert_mode = False

    @property
    def navigation_mode(self) -> NavigationMode:
        """Return the active keyboard navigation mode."""
        return self._navigation_mode

    @property
    def is_vim_insert_mode(self) -> bool:
        """Return whether this input is currently accepting Vim text input."""
        return self._navigation_mode is NavigationMode.VIM and self._vim_insert_mode

    def set_navigation_mode(self, mode: NavigationMode) -> None:
        """Change the keyboard navigation mode and reset Vim insert state."""
        self._navigation_mode = mode
        self._vim_insert_mode = False

    async def _on_key(self, event: Key) -> None:
        if (
            not self.is_vim_insert_mode
            and self._is_global_navigation_key(event.key)
            and isinstance(self.screen, NavigationScreen)
            and self.screen.handle_global_key(event)
        ):
            return
        if self._navigation_mode is NavigationMode.ARROWS:
            await super()._on_key(event)
            return
        if self._navigation_mode is NavigationMode.EMACS:
            if event.key == "ctrl+b":
                self.action_cursor_left()
                self._consume(event)
                return
            if event.key == "ctrl+f":
                self.action_cursor_right()
                self._consume(event)
                return
            if event.key == "ctrl+n":
                self.screen.focus_next()
                self._consume(event)
                return
            if event.key == "ctrl+p":
                self.screen.focus_previous()
                self._consume(event)
                return
            await super()._on_key(event)
            return
        if self._vim_insert_mode:
            if event.key == "escape":
                self._vim_insert_mode = False
                self._consume(event)
                return
            await super()._on_key(event)
            return
        if event.key == "i":
            self._vim_insert_mode = True
            self._consume(event)
            return
        if event.key in {"left", "right", "up", "down"}:
            self._consume(event)
            return
        if event.key == "h":
            self.action_cursor_left()
        elif event.key == "l":
            self.action_cursor_right()
        elif event.key == "j":
            self.screen.focus_next()
        elif event.key == "k":
            self.screen.focus_previous()
        else:
            self._consume(event)
            return
        self._consume(event)

    @staticmethod
    def _is_global_navigation_key(key: str) -> bool:
        """Return whether the application owns this normal-mode key."""
        return key in {
            "escape",
            "ctrl+q",
            "backspace",
            "q",
            "?",
            "question_mark",
            "ctrl+g",
            "ctrl+x",
            "ctrl+c",
        }

    @staticmethod
    def _consume(event: Key) -> None:
        event.stop()
        event.prevent_default()


class NavigationSelect(Select):
    """Select widget that participates in Vim and Emacs focus navigation."""

    def __init__(
        self,
        *args: object,
        mode: NavigationMode = NavigationMode.ARROWS,
        **kwargs: object,
    ) -> None:
        super().__init__(*args, **kwargs)
        self._navigation_mode = mode

    @property
    def navigation_mode(self) -> NavigationMode:
        """Return the active keyboard navigation mode."""
        return self._navigation_mode

    def set_navigation_mode(self, mode: NavigationMode) -> None:
        """Change the keyboard navigation mode."""
        self._navigation_mode = mode

    async def _on_key(self, event: Key) -> None:
        if self._navigation_mode is NavigationMode.VIM:
            if event.key == "j":
                self.screen.focus_next()
                NavigationInput._consume(event)
                return
            if event.key == "k":
                self.screen.focus_previous()
                NavigationInput._consume(event)
                return
        if self._navigation_mode is NavigationMode.EMACS:
            if event.key == "ctrl+n":
                self.screen.focus_next()
                NavigationInput._consume(event)
                return
            if event.key == "ctrl+p":
                self.screen.focus_previous()
                NavigationInput._consume(event)
                return
        await super()._on_key(event)


class NavigationScroll(VerticalScroll):
    """Focusable scroll container with mode-specific navigation keys."""

    can_focus = True

    def __init__(
        self,
        *args: object,
        mode: NavigationMode = NavigationMode.ARROWS,
        **kwargs: object,
    ) -> None:
        super().__init__(*args, **kwargs)
        self._navigation_mode = mode
        self._navigation_active = False

    @property
    def navigation_mode(self) -> NavigationMode:
        """Return the active keyboard navigation mode."""
        return self._navigation_mode

    @property
    def is_navigation_active(self) -> bool:
        """Return whether this scroll target has been entered."""
        return self._navigation_active

    def set_navigation_mode(self, mode: NavigationMode) -> None:
        """Change the keyboard navigation mode and leave scroll mode."""
        self._navigation_mode = mode
        self._navigation_active = False

    def _is_exit_key(self, key: str) -> bool:
        return key == "escape" or (
            self._navigation_mode is NavigationMode.VIM and key == "backspace"
        ) or (
            self._navigation_mode is NavigationMode.EMACS and key == "ctrl+g"
        )
    async def _on_key(self, event: Key) -> None:
        if self.app.focused is not self:
            await super()._on_key(event)
            return
        if event.key == "enter":
            self._navigation_active = True
            NavigationInput._consume(event)
            return
        if self._navigation_active:
            if self._is_exit_key(event.key):
                self._navigation_active = False
                NavigationInput._consume(event)
                return
            if self._navigation_mode is NavigationMode.VIM:
                if event.key == "j":
                    self.scroll_down(
                        animate=False,
                        immediate=True,
                        force=True,
                    )
                    NavigationInput._consume(event)
                    return
                if event.key == "k":
                    self.scroll_up(
                        animate=False,
                        immediate=True,
                        force=True,
                    )
                    NavigationInput._consume(event)
                    return
            if self._navigation_mode is NavigationMode.EMACS:
                if event.key == "ctrl+n":
                    self.scroll_down(
                        animate=False,
                        immediate=True,
                        force=True,
                    )
                    NavigationInput._consume(event)
                    return
                if event.key == "ctrl+p":
                    self.scroll_up(
                        animate=False,
                        immediate=True,
                        force=True,
                    )
                    NavigationInput._consume(event)
                    return
            await super()._on_key(event)
            return
        if self._navigation_mode is NavigationMode.VIM:
            if event.key == "j":
                self.screen.focus_next()
                NavigationInput._consume(event)
                return
            if event.key == "k":
                self.screen.focus_previous()
                NavigationInput._consume(event)
                return
        if self._navigation_mode is NavigationMode.EMACS:
            if event.key == "ctrl+n":
                self.screen.focus_next()
                NavigationInput._consume(event)
                return
            if event.key == "ctrl+p":
                self.screen.focus_previous()
                NavigationInput._consume(event)
                return
        await super()._on_key(event)


class NavigationButton(Button):
    """Button that participates in Vim and Emacs focus navigation."""

    def __init__(
        self,
        *args: object,
        mode: NavigationMode = NavigationMode.ARROWS,
        **kwargs: object,
    ) -> None:
        super().__init__(*args, **kwargs)
        self._navigation_mode = mode

    def set_navigation_mode(self, mode: NavigationMode) -> None:
        """Change the keyboard navigation mode."""
        self._navigation_mode = mode

    async def _on_key(self, event: Key) -> None:
        if self._navigation_mode is NavigationMode.VIM:
            if event.key == "j":
                self.screen.focus_next()
                NavigationInput._consume(event)
                return
            if event.key == "k":
                self.screen.focus_previous()
                NavigationInput._consume(event)
                return
        if self._navigation_mode is NavigationMode.EMACS:
            if event.key == "ctrl+n":
                self.screen.focus_next()
                NavigationInput._consume(event)
                return
            if event.key == "ctrl+p":
                self.screen.focus_previous()
                NavigationInput._consume(event)
                return
        await super()._on_key(event)


class NavigationScreen(Screen[None]):
    """Screen base that updates every navigation-aware control as a group."""
    DEFAULT_CSS = """
    .screen-actions {
        layout: horizontal;
        width: 100%;
        height: auto;
    }
    .screen-actions > Button {
        width: 1fr;
        min-width: 0;
    }
    NavigationScroll {
        height: 1fr;
        overflow-y: auto;
    }
    """

    def __init__(self, navigation_mode: NavigationMode = NavigationMode.ARROWS) -> None:
        super().__init__()
        self._navigation_mode = navigation_mode

    def set_navigation_mode(self, mode: NavigationMode) -> None:
        """Apply a navigation mode to this screen and its child controls."""
        self._navigation_mode = mode
        for widget in self.query("*"):
            if isinstance(
                widget,
                (NavigationInput, NavigationSelect, NavigationButton, NavigationScroll),
            ):
                widget.set_navigation_mode(mode)

    def handle_global_key(self, event: Key) -> bool:
        """Forward a global key to the owning application."""
        handler = cast(NavigationEventHandler, self.app)
        return handler.on_key(event)
