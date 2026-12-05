# TUI Theme and Screen Presentation Design

## Goal

Provide a reusable presentation theme for the Textual dashboard so the home, repository, settings, and log screens share a coherent visual language without moving data-fetching or workflow logic into presentation components.

## Scope

The first implementation establishes semantic theme tokens and dumb reusable widgets. Subsequent pull requests migrate existing screens independently:

1. Theme foundation and reusable presentation components.
2. Repository management and structured conversation inspection.
3. Log screen presentation and live watching behavior.
4. Settings/dashboard styling and navigation cleanup.

Existing `LogScreen` and `RepositoryManagementScreen` remain the starting contracts; this design refines them rather than adding duplicate screens.

## Architecture

`TuiTheme` is an immutable value object owned by the presentation layer. It exposes semantic values rather than screen-specific colors:

- surfaces: screen, panel, raised panel, input
- borders: normal, focused, selected
- text: primary, muted, inverse
- status: success, warning, error, information
- accents: primary and secondary
- spacing and sizing constants used by reusable components

The composition root creates the production theme and injects it into screen constructors. Screens may use a default theme for compatibility, but tests can provide a deterministic theme. The theme must not be imported by domain or application layers.

Reusable components are dumb Textual widgets or CSS-producing presentation helpers:

- `ThemeScreen`: shared screen-level layout and navigation conventions.
- `ThemePanel`: titled bordered panel with consistent spacing.
- `ThemeStatus`: semantic status label/badge.
- `ThemeActionBar`: grouped actions and keyboard hints.
- `ThemeEmptyState`: consistent empty, loading, and unavailable states.
- `ThemeTable` or equivalent structured row presentation where existing data is tabular.

Components receive already-prepared display values. They do not call settings services, log providers, repositories, or conversation stores.

## Screen behavior

### Repositories

The repositories screen remains the user-facing location for allowed repositories and repository management. It will present:

- allowed/verified repositories;
- registered credential provenance without exposing secret values;
- register, remove, and inspect actions;
- structured conversation-content inspection using existing service ports;
- success, empty, loading, and error states through shared theme components.

Generic settings must not regain repository-management actions.

### Logs

The log screen remains a dedicated screen opened from the dashboard. It will use the same theme components for:

- timestamped entries;
- severity/status styling;
- bounded refresh and pause controls;
- empty, unavailable, and error states;
- readable structured entries rather than raw undifferentiated text where the existing provider supplies enough data.
All detail screens, including logs, must be keyboard-navigable. In Vim navigation mode they use the project's Vim keymaps for focus movement and actions without requiring mouse interaction; this requirement is implemented in the later screen slices.

### Settings

Settings will retain its current service boundaries and credential write-only behavior. The work is presentation and navigation clarity: distinguish general settings from credentials, improve hierarchy and actions, and remove confusing repository-management duplication.

## Testing

Each screen change gets behavior-focused Textual tests covering visible labels, navigation, actions, empty/error states, and injected theme usage. Tests must not assert private implementation details or global CSS strings when a semantic widget state is available. The full repository checks remain:

```text
uv run python -m pytest tests/ -x -q
uv run ruff check src tests
```

## Commit and pull-request boundaries

Each changed file receives its own conventional commit. Each screen/theme slice uses its own linked worktree, branch, and pull request. A slice is merged and verified before its worktree and local branch are removed. Dirty or unmerged worktrees are never deleted.

## Non-goals

- No domain or application-layer theme dependency.
- No replacement of Textual.
- No change to repository credential storage, API payloads, or persisted settings contracts.
- No new generic settings abstraction that duplicates existing ports.
