import pytest
from textual.app import App, ComposeResult
from textual.widgets import Button

from pr_auto_reviewer.presentation.tui.button_row import TuiButtonRow


class ButtonRowApp(App[None]):
    def compose(self) -> ComposeResult:
        with TuiButtonRow(id="actions"):
            yield Button("First", id="first")
            yield Button("Second", id="second")
            yield Button("Third", id="third")


class ButtonRowTests:
    __test__ = True

    @pytest.mark.asyncio
    async def test_row_contains_buttons_in_declared_order(self) -> None:
        async with ButtonRowApp().run_test() as pilot:
            row = pilot.app.query_one("#actions", TuiButtonRow)
            assert [button.id for button in row.query(Button)] == [
                "first",
                "second",
                "third",
            ]
            assert "width: 1fr" in TuiButtonRow.DEFAULT_CSS
            assert "width: 100%" in TuiButtonRow.DEFAULT_CSS
