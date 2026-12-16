from enum import StrEnum


class NavigationIntent(StrEnum):
    """Global actions produced from a navigation key."""

    BACK = "back"
    HELP = "help"
    QUIT = "quit"
    NONE = "none"
