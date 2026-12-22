from __future__ import annotations

from dataclasses import dataclass

from pr_auto_reviewer.presentation.tui.navigation import NavigationMode
from pr_auto_reviewer.presentation.tui.navigation_intent import NavigationIntent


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

    def back_key(self) -> str:
        """Return the active mode's screen-history key."""
        return {
            NavigationMode.ARROWS: "escape",
            NavigationMode.VIM: "backspace",
            NavigationMode.EMACS: "ctrl+g",
        }[self.mode]

    def bindings(self) -> tuple[tuple[str, str], ...]:
        """Return user-facing global bindings for the active mode."""
        return {
            NavigationMode.ARROWS: (
                ("Left/Right", "Move within horizontal groups"),
                ("Up/Down", "Move within vertical groups"),
                ("Escape", "Back or dismiss modal"),
                ("Ctrl-Q", "Quit"),
                ("?", "Help"),
            ),
            NavigationMode.VIM: (
                ("h/l", "Move within horizontal groups"),
                ("j/k", "Move within vertical groups"),
                ("i", "Enter insert mode"),
                ("Escape", "Return to normal mode"),
                ("Backspace", "Back or dismiss modal"),
                ("q", "Quit"),
                ("?", "Help"),
            ),
            NavigationMode.EMACS: (
                ("Left/Right", "Move within horizontal groups"),
                ("Up/Down", "Move within vertical groups"),
                ("Ctrl-F/B", "Move right/left within horizontal groups"),
                ("Ctrl-N/P", "Move down/up within vertical groups"),
                ("Ctrl-G", "Back or dismiss modal"),
                ("Ctrl-X Ctrl-C", "Quit"),
                ("?", "Help"),
            ),
        }[self.mode]
