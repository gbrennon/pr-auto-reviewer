import pytest

from pr_auto_reviewer.presentation.tui.components.navigation import NavigationMode
from pr_auto_reviewer.presentation.tui.handlers.navigation_controller import (
    NavigationController,
)
from pr_auto_reviewer.presentation.tui.handlers.navigation_intent import (
    NavigationIntent,
)


@pytest.mark.parametrize(
    ("mode", "back_key", "quit_key"),
    (
        (NavigationMode.ARROWS, "escape", "ctrl+q"),
        (NavigationMode.VIM, "backspace", "q"),
        (NavigationMode.EMACS, "ctrl+g", "ctrl+x,ctrl+c"),
    ),
)
def test_global_bindings_map_by_mode(
    mode: NavigationMode, back_key: str, quit_key: str
) -> None:
    controller = NavigationController(mode)

    assert controller.intent_for(back_key) is NavigationIntent.BACK
    assert controller.intent_for(quit_key) is NavigationIntent.QUIT
    assert controller.intent_for("?") is NavigationIntent.HELP


def test_vim_insert_mode_does_not_intercept_global_keys() -> None:
    controller = NavigationController(NavigationMode.VIM)

    assert controller.intent_for("q", insert_mode=True) is NavigationIntent.NONE
    assert controller.intent_for("?", insert_mode=True) is NavigationIntent.NONE
    assert controller.intent_for("backspace", insert_mode=True) is NavigationIntent.NONE
    assert controller.intent_for("ctrl+backspace") is NavigationIntent.NONE
