from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import Label, Static


class ThemePanel(Vertical):
    """Render a consistently titled panel from already-prepared display text."""

    DEFAULT_CSS = """
    ThemePanel {
        border: round $border;
        background: $panel;
        margin: 1 1 0 1;
        padding: 0 1 1 1;
        height: auto;
        min-height: 3;
    }
    ThemePanel > .theme-panel-title {
        color: $text-muted;
        text-style: bold;
        padding: 0 1;
        margin: 0 -1 1 -1;
        background: $raised-panel;
    }
    ThemePanel > .theme-panel-content {
        color: $text;
    }
    """

    def __init__(self, title: str, content: str, *, id: str | None = None) -> None:
        super().__init__(id=id)
        self._title = title
        self._content = content

    def compose(self) -> ComposeResult:
        yield Label(self._title, classes="theme-panel-title")
        yield Static(self._content, classes="theme-panel-content")

    def update_content(self, content: str) -> None:
        """Update panel content without changing its title or layout."""
        self._content = content
        self.query_one(".theme-panel-content", Static).update(content)
