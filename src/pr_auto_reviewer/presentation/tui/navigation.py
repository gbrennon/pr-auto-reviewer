from __future__ import annotations

from collections.abc import Callable
from enum import StrEnum
from typing import Protocol, cast

from textual.containers import Container
from textual.events import Key
from textual.screen import Screen
from textual.widget import Widget
from textual.widgets import Button, Input, Select


class NavigationEventHandler(Protocol):
    """Handle global navigation events for nested screens."""

    def on_key(self, event: Key) -> bool: ...


class NavigationOrientation(StrEnum):
    """Visual orientation used to select directional focus keys."""

    HORIZONTAL = "horizontal"
    VERTICAL = "vertical"


class NavigationContainer(Container):
    """Container with an explicit orientation for keyboard focus movement."""

    def __init__(
        self,
        *children: Widget,
        orientation: NavigationOrientation = NavigationOrientation.VERTICAL,
        **kwargs: object,
    ) -> None:
        super().__init__(*children, **kwargs)
        self.orientation = orientation
        self.styles.layout = orientation.value


class NavigationFocusTraversal:
    """Move focus through the oriented containers surrounding a widget."""

    @classmethod
    def move(
        cls,
        widget: Widget,
        orientation: NavigationOrientation,
        forward: bool,
    ) -> bool:
        """Move focus in an orientation, bubbling outward at local edges."""
        for container in cls._oriented_ancestors(widget):
            if cls._orientation_of(container) is not orientation:
                continue
            focusable = cls._owned_focusable(container)
            target = cls._target(container, widget, focusable, forward)
            if target is not None:
                target.focus()
                return True
        return False

    @classmethod
    def _oriented_ancestors(cls, widget: Widget) -> tuple[Widget, ...]:
        ancestors: list[Widget] = []
        current: Widget | None = widget
        while current is not None:
            if cls._orientation_of(current) is not None:
                ancestors.append(current)
            current = current.parent
        return tuple(ancestors)

    @classmethod
    def _owned_focusable(cls, container: Widget) -> tuple[Widget, ...]:
        return tuple(
            candidate
            for candidate in container.walk_children()
            if candidate.can_focus and candidate.display
        )

    @classmethod
    def _nearest_oriented_ancestor(cls, widget: Widget) -> Widget | None:
        current: Widget | None = widget
        while current is not None:
            if cls._orientation_of(current) is not None:
                return current
            current = current.parent
        return None

    @classmethod
    def _target(
        cls,
        container: Widget,
        current: Widget,
        focusable: tuple[Widget, ...],
        forward: bool,
    ) -> Widget | None:
        current_group = cls._nearest_oriented_ancestor(current)
        if current_group is container:
            index = focusable.index(current) + (1 if forward else -1)
            return focusable[index] if 0 <= index < len(focusable) else None
        candidates = tuple(
            candidate
            for candidate in focusable
            if cls._nearest_oriented_ancestor(candidate) is not current_group
        )
        nodes = container.walk_children(with_self=True)
        current_index = nodes.index(current)
        ordered = tuple(
            candidate
            for candidate in candidates
            if (nodes.index(candidate) > current_index) == forward
        )
        return (ordered[0] if forward else ordered[-1]) if ordered else None

    @staticmethod
    def _orientation_of(widget: Widget) -> NavigationOrientation | None:
        orientation = getattr(widget, "orientation", None)
        if isinstance(orientation, NavigationOrientation):
            return orientation
        return NavigationOrientation.VERTICAL if isinstance(widget, Screen) else None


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
        if not self.is_vim_insert_mode and self._dispatch_screen_action(event):
            return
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
                NavigationFocusTraversal.move(
                    self, NavigationOrientation.VERTICAL, True
                )
                self._consume(event)
                return
            if event.key == "ctrl+p":
                NavigationFocusTraversal.move(
                    self, NavigationOrientation.VERTICAL, False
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

    def _dispatch_screen_action(self, event: Key) -> bool:
        screen = self.screen
        action_factory = getattr(screen, "navigation_action_for_key", None)
        action = action_factory(event.key) if action_factory is not None else None
        if action is None:
            return False
        action()
        self._consume(event)
        return True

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
        movement = self._movement_for_key(event.key)
        if movement is not None:
            NavigationFocusTraversal.move(self, *movement)
            NavigationInput._consume(event)
            return
        await super()._on_key(event)

    def _movement_for_key(self, key: str) -> tuple[NavigationOrientation, bool] | None:
        if self._navigation_mode is NavigationMode.VIM:
            return {
                "h": (NavigationOrientation.HORIZONTAL, False),
                "l": (NavigationOrientation.HORIZONTAL, True),
                "j": (NavigationOrientation.VERTICAL, True),
                "k": (NavigationOrientation.VERTICAL, False),
            }.get(key)
        if self._navigation_mode is NavigationMode.EMACS:
            return {
                "left": (NavigationOrientation.HORIZONTAL, False),
                "right": (NavigationOrientation.HORIZONTAL, True),
                "up": (NavigationOrientation.VERTICAL, False),
                "down": (NavigationOrientation.VERTICAL, True),
                "ctrl+n": (NavigationOrientation.VERTICAL, True),
                "ctrl+p": (NavigationOrientation.VERTICAL, False),
            }.get(key)
        return None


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
        movement = self._movement_for_key(event.key)
        if movement is not None:
            NavigationFocusTraversal.move(self, *movement)
            NavigationInput._consume(event)
            return
        await super()._on_key(event)

    def _movement_for_key(self, key: str) -> tuple[NavigationOrientation, bool] | None:
        if self._navigation_mode is NavigationMode.VIM:
            return {
                "h": (NavigationOrientation.HORIZONTAL, False),
                "l": (NavigationOrientation.HORIZONTAL, True),
                "j": (NavigationOrientation.VERTICAL, True),
                "k": (NavigationOrientation.VERTICAL, False),
            }.get(key)
        if self._navigation_mode is NavigationMode.EMACS:
            return {
                "left": (NavigationOrientation.HORIZONTAL, False),
                "right": (NavigationOrientation.HORIZONTAL, True),
                "up": (NavigationOrientation.VERTICAL, False),
                "down": (NavigationOrientation.VERTICAL, True),
                "ctrl+n": (NavigationOrientation.VERTICAL, True),
                "ctrl+p": (NavigationOrientation.VERTICAL, False),
            }.get(key)
        return None


class NavigationScreen(Screen[None]):
    """Screen base that updates every navigation-aware control as a group."""

    def navigation_action_for_key(self, key: str) -> Callable[[], None] | None:
        """Return a screen action for a key handled before focused inputs."""
        return None

    def __init__(
        self,
        navigation_mode: NavigationMode = NavigationMode.ARROWS,
        orientation: NavigationOrientation = NavigationOrientation.VERTICAL,
    ) -> None:
        super().__init__()
        self._navigation_mode = navigation_mode
        self.orientation = orientation

    def set_navigation_mode(self, mode: NavigationMode) -> None:
        """Apply a navigation mode to this screen and its child controls."""
        self._navigation_mode = mode
        for widget in self.query("*"):
            if isinstance(
                widget, (NavigationInput, NavigationSelect, NavigationButton)
            ):
                widget.set_navigation_mode(mode)

    def handle_global_key(self, event: Key) -> bool:
        """Forward a global key to the owning application."""
        handler = cast(NavigationEventHandler, self.app)
        return handler.on_key(event)
