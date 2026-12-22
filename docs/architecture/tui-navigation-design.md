# Global TUI Navigation Design

Scope: Define global keyboard behavior for every Textual screen and navigation-aware control.

## Mode contracts

The application owns one global navigation controller. Screens and navigation-aware controls
consume the active mode; they do not define conflicting quit/back meanings.

| Mode | Back | Quit | Help |
| --- | --- | --- | --- |
| Standard | `Escape` | `Ctrl-Q`, confirmed | `?` |
| Vim normal | `Backspace` | `q`, confirmed | `?` |
| Vim insert | `Escape` exits insert mode | Input receives the key | `?` is input |
| Emacs | `Ctrl-G` cancel/back | `Ctrl-X Ctrl-C`, confirmed | `?` |

In Vim insert mode, focused input receives every key except `Escape`. No screen or application
binding may run while insert mode owns the key. In normal modes, the global controller handles
back, quit, and help before screen-specific bindings.

## Components

- `NavigationController`: maps mode and key events to back, help, or quit intents.
- `QuitConfirmationScreen`: owned Textual modal that confirms application exit.
- `NavigationHelpScreen`: modal overlay showing the active mode's generated key map and
  orientation-specific focus instructions; the active back key dismisses it.
- `NavigationContainer`: declares `NavigationOrientation.HORIZONTAL` or
  `NavigationOrientation.VERTICAL` for focus traversal.
- `NavigationInput`, `NavigationSelect`, and `NavigationButton`: delegate mode-aware focus and
  editing behavior to the controller without embedding screen-specific actions.

The composition root injects the controller into the dashboard application. Help content is
generated from the active mode's bindings, so it cannot drift from behavior. `?` is only
intercepted in normal mode; Vim insert inputs receive it as ordinary text.

Focus movement uses the innermost oriented container and bubbles to outer containers at an
edge. Per-screen `q` back bindings are removed or neutralized. Screen-specific actions remain
available through explicit controls and existing application bindings, but global quit/back
precedence is consistent across nested screens.

## Verification

Tests cover every mode's back/quit/help mapping, Vim insert-mode precedence for `q`, `?`, and
`Backspace`, Escape returning to normal mode without popping a screen, confirmation cancel/accept,
and help content for the active mode on a nested screen.
