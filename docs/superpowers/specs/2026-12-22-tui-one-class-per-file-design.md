# TUI One-Class-Per-File Refactor

## Goal

Refactor every production and test file touched by PR #355 so each Python file defines at most one class, without changing navigation behavior or public import paths.

## Design

Split the classes currently grouped in `presentation/tui/navigation.py` into focused modules: navigation protocol/types, orientation, container, focus traversal, navigation mode, input, select, button, and screen. Keep `navigation.py` as a compatibility facade that re-exports the existing public names, so consumers and tests can retain stable imports.

Split touched test helper classes into modules grouped by the behavior they exercise. Test modules may import helpers from those modules; no test behavior or assertions change.

All cross-module dependencies point toward the smallest abstractions and avoid import cycles. Runtime behavior, key mappings, focus traversal, and dashboard APIs remain unchanged.

## Verification

Run the focused TUI tests, Ruff, `git diff --check`, and the full required suite:

```bash
python -m pytest tests/ -x -q
```
