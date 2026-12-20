from textual.containers import Horizontal
from textual.widgets import Button

__all__ = ["Button", "TuiButtonRow"]


class TuiButtonRow(Horizontal):
    """Lay out direct button children evenly across a full-width row."""

    DEFAULT_CSS = """
    TuiButtonRow {
        width: 100%;
        height: auto;
        margin: 0 1;
    }

    TuiButtonRow > Button {
        width: 1fr;
        min-width: 0;
        height: 3;
        margin: 0 1;
    }
    """
