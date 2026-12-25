from pr_auto_reviewer.presentation.tui.key_hint_bar import KeyHintBar
from pr_auto_reviewer.presentation.tui.navigation import NavigationMode


def test_key_hint_bar_renders_navigation_mode_and_actions() -> None:
    bar = KeyHintBar(
        NavigationMode.VIM,
        (("r", "Refresh"), ("escape", "Back")),
    )

    assert str(bar.render()) == "h/l move  j/k scroll  r Refresh  Esc Back"
