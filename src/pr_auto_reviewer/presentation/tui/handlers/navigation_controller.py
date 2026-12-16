from __future__ import annotations

from dataclasses import dataclass

from pr_auto_reviewer.presentation.tui.components.navigation import NavigationMode
from pr_auto_reviewer.presentation.tui.handlers.navigation_intent import (
    NavigationIntent,
)


@dataclass(frozen=True)
class NavigationController:
    """Describe global key bindings for the active navigation mode."""

    mode: NavigationMode

    def intent_for(self, key: str, *, insert_mode: bool = False) -> NavigationIntent:
        """Return the global intent for a key, respecting input precedence."""
        if insert_mode:
            return NavigationIntent.NONE
        normalized_key = "?" if key == "question_mark" else key
        bindings = {
            NavigationMode.ARROWS: {
                "escape": NavigationIntent.BACK,
                "ctrl+q": NavigationIntent.QUIT,
            },
            NavigationMode.VIM: {
                "backspace": NavigationIntent.BACK,
                "q": NavigationIntent.QUIT,
            },
            NavigationMode.EMACS: {
                "ctrl+g": NavigationIntent.BACK,
                "ctrl+x,ctrl+c": NavigationIntent.QUIT,
            },
        }[self.mode]
        return bindings.get(
            normalized_key,
            NavigationIntent.HELP if normalized_key == "?" else NavigationIntent.NONE,
        )

    def bindings(self) -> tuple[tuple[str, str], ...]:
        """Return user-facing global bindings for the active mode."""
        return {
            NavigationMode.ARROWS: (
                ("Arrow keys", "Move focus"),
                ("Escape", "Back"),
                ("Ctrl-Q", "Quit"),
                ("?", "Help"),
            ),
            NavigationMode.VIM: (
                ("h/j/k/l", "Move focus and cursor"),
                ("i", "Enter insert mode"),
                ("Escape", "Return to normal mode"),
                ("Backspace", "Back"),
                ("q", "Quit"),
                ("?", "Help"),
            ),
            NavigationMode.EMACS: (
                ("Ctrl-B/F", "Move cursor"),
                ("Ctrl-N/P", "Move focus"),
                ("Ctrl-G", "Back"),
                ("Ctrl-X Ctrl-C", "Quit"),
                ("?", "Help"),
            ),
        }[self.mode]
