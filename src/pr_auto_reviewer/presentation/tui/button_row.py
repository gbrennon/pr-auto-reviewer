from textual.widgets import Button

from pr_auto_reviewer.presentation.tui.navigation import (
    NavigationContainer,
    NavigationOrientation,
)


class TuiButtonRow(NavigationContainer):
    """Lay out direct button children evenly across a full-width row."""

    def __init__(self, *children: object, **kwargs: object) -> None:
        super().__init__(
            *children,
            orientation=NavigationOrientation.HORIZONTAL,
            **kwargs,
        )

    DEFAULT_CSS = f"""
    TuiButtonRow {{
        width: 100%;
        height: auto;
        margin: 0 1;
    }}

    TuiButtonRow > {Button.__name__} {{
        width: 1fr;
        min-width: 0;
        height: 3;
        margin: 0 1;
    }}
    """
