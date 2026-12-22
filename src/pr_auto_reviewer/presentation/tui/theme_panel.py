from __future__ import annotations

from textual.app import ComposeResult
from textual.widgets import Label, Static

from pr_auto_reviewer.presentation.tui.navigation import NavigationContainer
from pr_auto_reviewer.presentation.tui.theme import TuiTheme


class ThemePanel(NavigationContainer):
    """Render a consistently titled panel from already-prepared display text."""

    DEFAULT_CSS = """
    ThemePanel {
        margin: 1 1 0 1;
        padding: 0 1 1 1;
        height: auto;
        min-height: 3;
    }
    ThemePanel > .theme-panel-title {
        text-style: bold;
        padding: 0 1;
        margin: 0 -1 1 -1;
    }
    """

    def __init__(
        self,
        title: str,
        content: str,
        theme: TuiTheme | None = None,
        *,
        id: str | None = None,
    ) -> None:
        super().__init__(id=id)
        self._title = title
        self._content = content
        self._theme = theme or TuiTheme()

    def on_mount(self) -> None:
        """Apply injected semantic tokens after child widgets are composed."""
        self.styles.background = self._theme.panel
        self.styles.border = ("round", self._theme.border)
        title = self.query_one(".theme-panel-title", Label)
        title.styles.color = self._theme.text_muted
        title.styles.background = self._theme.raised_panel
        self.query_one(".theme-panel-content", Static).styles.color = self._theme.text

    def compose(self) -> ComposeResult:
        yield Label(self._title, classes="theme-panel-title")
        yield Static(self._content, classes="theme-panel-content")

    def update_content(self, content: str) -> None:
        """Update panel content without changing its title or layout."""
        self.query_one(".theme-panel-content", Static).update(content)
