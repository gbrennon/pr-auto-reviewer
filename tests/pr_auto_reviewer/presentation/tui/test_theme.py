from pr_auto_reviewer.presentation.tui.components.theme import TuiTheme


def test_theme_exposes_semantic_textual_variables() -> None:
    theme = TuiTheme()

    assert theme.variables() == {
        "screen": "#10151c",
        "panel": "#18212b",
        "raised-panel": "#202c38",
        "input-surface": "#0c1117",
        "border": "#526579",
        "border-focus": "#62b5ff",
        "text": "#e7edf4",
        "text-muted": "#9aaabd",
        "text-inverse": "#10151c",
        "accent": "#62b5ff",
        "accent-secondary": "#b99aff",
        "success": "#62d196",
        "warning": "#f2c66d",
        "error": "#ff7f89",
        "information": "#78c8e8",
    }
