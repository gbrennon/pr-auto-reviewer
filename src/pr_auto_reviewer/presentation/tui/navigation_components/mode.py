from __future__ import annotations

from enum import StrEnum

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
