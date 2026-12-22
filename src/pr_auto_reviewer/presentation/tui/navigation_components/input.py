from __future__ import annotations

from textual.events import Key
from textual.widgets import Input

from .focus_traversal import NavigationFocusTraversal
from .mode import NavigationMode
from .orientation import NavigationOrientation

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
        from .screen import NavigationScreen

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
            if event.key in {"ctrl+n", "ctrl+p"}:
                NavigationFocusTraversal.move(
                    self,
                    NavigationOrientation.VERTICAL,
                    event.key == "ctrl+n",
                )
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
            NavigationFocusTraversal.move(self, NavigationOrientation.VERTICAL, True)
        elif event.key == "k":
            NavigationFocusTraversal.move(self, NavigationOrientation.VERTICAL, False)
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
