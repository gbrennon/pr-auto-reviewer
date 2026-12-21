from textual.containers import Horizontal
from textual.widgets import Button


class TuiButtonRow(Horizontal):
    """Lay out direct button children evenly across a full-width row."""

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
