# Status TUI

`prar daemon status` opens the live Textual terminal user interface when stdout is an interactive terminal. The dashboard reads the daemon status snapshot once per second and updates only changed table cells, preserving the table cursor during refreshes.

## Dashboard

| Key | Action |
|---|---|
| `q` | Quit the dashboard |
| `s` | Cycle sorting by platform, repository, or status |
| `r` | Refresh immediately |
| `p` | Pause or resume automatic refresh |
| `e` | Open the settings screen |
| `n` | Open the grouped screen directory |

The dashboard displays daemon state, allowed repositories, API capabilities, active review progress, errors, and the last refresh time. Press `n` to open the screen directory, which groups nested screens under the same `repo`, `review`, `config`, and `daemon` concepts used by the CLI. Redirected or non-interactive output uses the plain-text status report instead of Textual.

## Settings screen

Press `e` to open the full-screen settings editor. Press `q` or `Escape` to return to the dashboard.

On short terminals, the settings screen scrolls vertically instead of clipping the settings
list. Focus navigation automatically brings controls such as Save and Unset into the visible
viewport.

Settings values are displayed without exposing secret values. Tokens and other secret settings are write-only: they can be entered or replaced, but never read back into the interface.

The settings screen supports:

- Saving or unsetting a named setting.
- Adding a repository with separate manager and reviewer token fields.
- Removing a repository from the allow list.
- Selecting the keyboard navigation mode.

Repository token fields are masked and are never included in rendered settings output.

## Navigation modes

The default mode is `arrows`. Set the mode from the settings screen or with:

```bash
prar config set TUI_NAVIGATION_MODE arrows
```

Supported modes apply to the active control on every screen, including the dashboard,
settings screen, and future screens pushed by the app. Focus movement follows the innermost
container's `horizontal` or `vertical` orientation and bubbles to the surrounding container
at an edge. Arrow-key behavior remains the standard Textual behavior.

### Arrows

The standard Textual input behavior. Arrow keys move the cursor, and Tab/Shift-Tab
move focus between controls.

### Vim

- `h`/`l` move focus within horizontal containers.
- `j`/`k` move focus within vertical containers.
- Press `i` to enter insert mode.
- Press `Escape` to leave insert mode.
- Arrow keys do not move the cursor in Vim mode.
- While a `NavigationInput` is in insert mode, all ordinary text keys are inserted
  and do not move focus.

### Emacs

- `ArrowLeft`/`ArrowRight` move within horizontal containers.
- `ArrowUp`/`ArrowDown` and `Ctrl-p`/`Ctrl-n` move within vertical containers.
- `Ctrl-b`/`Ctrl-f` move by character in inputs.
- Text objects and word motions are not implemented.
- `Ctrl-p` is reserved for previous-control movement; the command palette is
  available with `Ctrl-Shift-p`.

Press `?` to open a modal showing the active mode's bindings and orientation rules. The
mode's back key dismisses the modal without leaving the underlying screen.

## Live review progress

While the daemon reviews a pull request, the dashboard reports the repository, pull request number, phase, turn, and latest action. Progress events are written to the shared runtime status file so a separately launched TUI observes the active review without restarting the daemon.
