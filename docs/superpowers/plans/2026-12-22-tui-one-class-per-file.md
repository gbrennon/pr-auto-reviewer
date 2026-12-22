# TUI One-Class-Per-File Refactor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Split every class in the PR #355 TUI files into one-class-per-file modules while preserving behavior and import compatibility.

**Architecture:** Move each production class into a focused module under `presentation/tui/navigation/`; use `navigation.py` as a compatibility facade re-exporting the public names. Keep `StatusDashboard` separate and split test helpers into focused test-support modules where needed.

**Tech Stack:** Python, Textual, pytest, Ruff, uv.

## Global Constraints

- Preserve all existing public names imported from `pr_auto_reviewer.presentation.tui.navigation`.
- Preserve navigation behavior, key mappings, focus traversal, and timer behavior.
- Keep one class definition per Python file.
- No comments in Python source; use docstrings.

---

### Task 1: Map imports and establish navigation package

**Files:**
- Create: `src/pr_auto_reviewer/presentation/tui/navigation/__init__.py`
- Create: `src/pr_auto_reviewer/presentation/tui/navigation/types.py`
- Modify: `src/pr_auto_reviewer/presentation/tui/navigation.py`
- Test: `tests/pr_auto_reviewer/presentation/tui/test_navigation.py`

- [ ] Record the current public names and import graph with `rg`.
- [ ] Create the package and move `NavigationEventHandler`, `NavigationOrientation`, and `NavigationMode` into `types.py`.
- [ ] Change `navigation.py` into a compatibility facade that imports and re-exports all existing public names.
- [ ] Run `uv run pytest tests/pr_auto_reviewer/presentation/tui/test_navigation.py -q --no-cov`.
- [ ] Commit the package/facade boundary.

### Task 2: Split traversal and container classes

**Files:**
- Create: `src/pr_auto_reviewer/presentation/tui/navigation/container.py`
- Create: `src/pr_auto_reviewer/presentation/tui/navigation/focus_traversal.py`
- Modify: `src/pr_auto_reviewer/presentation/tui/navigation/__init__.py`
- Test: `tests/pr_auto_reviewer/presentation/tui/test_navigation.py`

- [ ] Move `NavigationContainer` to `container.py` and `NavigationFocusTraversal` to `focus_traversal.py`.
- [ ] Update imports to depend on `types.py` and Textual primitives only.
- [ ] Re-export both classes from the package and facade.
- [ ] Run traversal and container tests.
- [ ] Commit the split.

### Task 3: Split input, select, button, and screen classes

**Files:**
- Create: `src/pr_auto_reviewer/presentation/tui/navigation/input.py`
- Create: `src/pr_auto_reviewer/presentation/tui/navigation/select.py`
- Create: `src/pr_auto_reviewer/presentation/tui/navigation/button.py`
- Create: `src/pr_auto_reviewer/presentation/tui/navigation/screen.py`
- Modify: `src/pr_auto_reviewer/presentation/tui/navigation/__init__.py`
- Modify: `src/pr_auto_reviewer/presentation/tui/navigation.py`
- Test: `tests/pr_auto_reviewer/presentation/tui/test_navigation.py`

- [ ] Move each class body without changing method signatures or behavior.
- [ ] Wire dependencies through focused imports: input/select/button consume traversal and types; screen consumes the event handler protocol and mode.
- [ ] Re-export all moved classes from both import surfaces.
- [ ] Run the complete TUI presentation test directory.
- [ ] Commit the production class split.

### Task 4: Split touched test helper classes

**Files:**
- Create: `tests/pr_auto_reviewer/presentation/tui/navigation_test_apps.py`
- Modify: `tests/pr_auto_reviewer/presentation/tui/test_navigation.py`
- Modify: `tests/pr_auto_reviewer/presentation/tui/test_navigation_mode_matrix.py`

- [ ] Move each helper `App`/`Screen` class into `navigation_test_apps.py` only if it is shared; otherwise place one helper per focused test-support module.
- [ ] Keep test modules limited to test functions and one class where a test class is required by pytest grouping.
- [ ] Update test imports and preserve all assertions.
- [ ] Run all TUI tests.
- [ ] Commit the test refactor.

### Task 5: Verify and integrate

**Files:**
- Modify: `docs/features/status-tui.md` only if import/module paths are documented.
- Modify: `docs/architecture/tui-navigation-design.md` only if module boundaries are documented.

- [ ] Run `uv run ruff check src/ tests/`.
- [ ] Run `git diff --check`.
- [ ] Run `python -m pytest tests/ -x -q`.
- [ ] Confirm `rg -n '^class ' src/pr_auto_reviewer/presentation/tui/navigation tests/pr_auto_reviewer/presentation/tui` shows no file with more than one class, excluding intentional pytest grouping files documented in the plan.
- [ ] Push the branch and verify PR #355 status.
