from __future__ import annotations

from collections.abc import Sequence

from textual.widgets import Static

from pr_auto_reviewer.presentation.tui.navigation import NavigationMode


class KeyHintBar(Static):
    """Display keyboard navigation and screen action hints at the bottom."""

    DEFAULT_CSS = """
    KeyHintBar {
        dock: bottom;
        width: 100%;
        height: 1;
        padding: 0 1;
        color: $text-muted;
        background: $panel;
    }
    """

    def __init__(
        self,
        mode: NavigationMode = NavigationMode.ARROWS,
        actions: Sequence[tuple[str, str]] = (),
    ) -> None:
        super().__init__(self._text(mode, actions), markup=False)

    @classmethod
    def _text(cls, mode: NavigationMode, actions: Sequence[tuple[str, str]]) -> str:
        navigation = {
            NavigationMode.ARROWS: "Arrow keys move",
            NavigationMode.VIM: "h/l move  j/k scroll",
            NavigationMode.EMACS: "Ctrl+N/P move  Ctrl+B/F edit",
        }[mode]
        action_text = "  ".join(
            f"{cls._label(key)} {description}" for key, description in actions
        )
        return f"{navigation}{f'  {action_text}' if action_text else ''}"

    @classmethod
    def _label(cls, key: str) -> str:
        labels = {"escape": "Esc", "pagedown": "PgDn", "pageup": "PgUp"}
        return labels.get(key, key.replace("ctrl+", "Ctrl+"))
