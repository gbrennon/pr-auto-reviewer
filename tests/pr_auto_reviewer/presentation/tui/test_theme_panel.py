from typing import Any, cast

import pytest
from textual.app import App
from textual.widgets import Static

from pr_auto_reviewer.presentation.tui.components.theme_panel import ThemePanel


class PanelApp(App[None]):
    def compose(self):
        yield ThemePanel("Status", "Ready", id="status")


@pytest.mark.asyncio
async def test_theme_panel_renders_title_and_updates_content() -> None:
    async with PanelApp().run_test() as pilot:
        panel = pilot.app.query_one("#status", ThemePanel)

        assert str(cast(Any, panel.query_one(".theme-panel-title")).render()) == "Status"
        assert str(cast(Any, panel.query_one(".theme-panel-content", Static)).render()) == "Ready"

        panel.update_content("Paused")
        assert (
            str(cast(Any, panel.query_one(".theme-panel-content", Static)).render())
            == "Paused"
        )
