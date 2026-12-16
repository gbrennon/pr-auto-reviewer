from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TuiTheme:
    """Semantic presentation tokens shared by dashboard screens."""

    screen: str = "#10151c"
    panel: str = "#18212b"
    raised_panel: str = "#202c38"
    input_surface: str = "#0c1117"
    border: str = "#526579"
    border_focus: str = "#62b5ff"
    text: str = "#e7edf4"
    text_muted: str = "#9aaabd"
    text_inverse: str = "#10151c"
    accent: str = "#62b5ff"
    accent_secondary: str = "#b99aff"
    success: str = "#62d196"
    warning: str = "#f2c66d"
    error: str = "#ff7f89"
    information: str = "#78c8e8"

    def variables(self) -> dict[str, str]:
        """Return semantic tokens in Textual variable form."""
        return {
            "screen": self.screen,
            "panel": self.panel,
            "raised-panel": self.raised_panel,
            "input-surface": self.input_surface,
            "border": self.border,
            "border-focus": self.border_focus,
            "text": self.text,
            "text-muted": self.text_muted,
            "text-inverse": self.text_inverse,
            "accent": self.accent,
            "accent-secondary": self.accent_secondary,
            "success": self.success,
            "warning": self.warning,
            "error": self.error,
            "information": self.information,
        }
