<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# Advanced settings on SettingsMenuBase

---

## PR Summary

**Title:** Refactor advanced settings onto shared menu base  
**PR:** TBD (not opened yet)  
**Branch:** `move-advanced-settings-onto-settingsmenubase` → `main`  
**Author:** @ikostan  
**Resolves:**

- [#1182 – [FEATURE] Move Advanced settings onto SettingsMenuBase](https://github.com/ikostan/SkyLockAssault/issues/1182)

**Milestone:** Milestone 27: Audio feedback fixes, architecture refactor & performance validation  
**Labels:** `refactoring`

### Purpose

A sub-issue of #621 (Region 6: Presentation & View Layers). It covers the Advanced part of the finding "Three settings sub-menus don't use `SettingsMenuBase`" and the `get_log_level_index()` finding.

`advanced_settings.gd` extended `Control` and kept its own copies of what `SettingsMenuBase` already does:

| Duplicated piece | Advanced before                                                                     | Now                                            |
|------------------|-------------------------------------------------------------------------------------|------------------------------------------------|
| Back path        | `_on_advanced_back_button_pressed()` popped the stack itself, no double-press guard | `_go_back()`                                   |
| Unexpected exit  | `_on_tree_exited()`                                                                 | Base `_teardown()`                             |
| Setup            | Own `process_mode`, `tree_exited` and `_intentional_exit`                           | Base `_ready()`                                |
| Focus            | Direct `Globals.ensure_initial_focus()` with a 4-control list                       | `_grab_initial_focus()` and the focus hooks    |
| Web overlay      | The same 10-line `eval()` block, written twice                                      | `_get_overlay_ids()`; the base builds the swap |
| Signal cleanup   | Manual connects, never disconnected                                                 | `safe_connect()`, disconnected on teardown     |
| Dead code        | `get_log_level_index()`, which read the nonexistent `Globals.current_log_level`     | Removed                                        |

For the player: a double-tapped Back (or Godot Back plus overlay Back in one frame) restores one menu, not two. Log level, FPS toggle and Reset behave as before.

---

## Confirm-first results

Both points were checked against `main` (`186c7b4`) before any code changed. Point 2 uses the new GUT suite (Key Change 5), run first against the old code.

- **1. Only Options opens Advanced: confirmed.**
  - The only production reference to `advanced_settings.tscn` is the `advanced_scene` preload in `options_menu.gd:26`. No `.tscn` instances it, and `GamePaths` has no constant for it.
  - Both ways in (the Advanced button and the JS callback `_on_advanced_pressed_js()`, `options_menu.gd:315`) go through `_on_advanced_settings_button_pressed()` → `_open_sub_menu()` (`options_menu.gd:442` → `:408-427`), which pushes Options onto `hidden_menus`.
  - The other files that load the scene are tests (`test_hidden_menu_stack.gd`, `test_fps_settings_integration.gd`, the two navigation regression suites).
- **2. Current exit behavior: confirmed.** ADV-01 to ADV-05 and ADV-08 pass on the old code and on the new code, unchanged:
  - Back (Godot method, Back button `pressed`, JS Back callback): Options shown, Options popped, focus back on its Advanced button, Advanced freed.
  - Unexpected exit: Options shown and popped. **Focus isn't restored on this path, before or after** (the base calls `_on_previous_menu_restored()` on Back only, like the old code).
  - Back with an empty stack: Advanced closes with no error.
  - A freed entry above Options is skipped (already true since #1211's `Globals.pop_hidden_menu()`).
- **"JS callbacks cleared" could only be checked on the new code.** The old `js_window` was typed `JavaScriptObject`, so a test double can't be injected (`Invalid cast`), and the four callbacks were never registered off web. ADV-10 to ADV-13 cover it on the new code.
- **Old code, other findings (from the same run):**
  - ADV-06 / 07: a double Back popped two menus (expected new behavior).
  - ADV-09: none of the five connections was ever disconnected.
  - ADV-14: a previous menu without the Advanced button raised the engine error `Node not found: "Panel/OptionsVBoxContainer/AdvancedSettingsButton"` (from `get_node()`), then logged the warning.
- **Issue line numbers had moved slightly:** Back is at `:207-261`, `_on_tree_exited()` at `:132-169`, the overlay blocks at `:150-166` and `:241-257`, `get_log_level_index()` at `:279-283`, and the opener at `options_menu.gd:442`.
- **Baseline on `main`:** full GUT suite 1,328/1,328.

---

## Key Changes

### 1. Extend the base (`advanced_settings.gd`)

- `extends SettingsMenuBase`, with `super()` first in `_ready()`.
- Removed the local `_intentional_exit`, `process_mode` and `tree_exited` setup, and the local `js_bridge_wrapper`, `os_wrapper` and `js_window` (the base declares them). `js_window` and the four callback refs are now `Variant`, as in Gameplay, so tests can inject doubles.

### 2. Base exit path and hooks

- `_on_advanced_back_button_pressed()` (Godot Back and the JS Back callback) now only calls `_go_back()`.
- `_get_menu_name()` returns "Advanced Settings"; `_get_initial_focus_control()` returns `log_lvl_option`; `_get_focus_controls()` returns the log level option, FPS toggle, Back and Reset; `_grab_initial_focus()` replaces the direct `ensure_initial_focus()` call.
- `_on_previous_menu_restored()` keeps the focus on Options' Advanced button, now with `get_node_or_null()` (path in `OPTIONS_ADVANCED_BUTTON_PATH`), so a missing button logs the warning without an engine error. Replacing the path lookup is #1100.
- `_get_overlay_ids()` returns `ADVANCED_OVERLAY_IDS` (`log-level-select`, `advanced-back-button`, `advanced-reset-button`, `fps-toggle`). The base shows the five Options buttons and hides these four in one eval on both exit paths, which replaces both hand-written `eval()` blocks.
- `_cleanup()` calls the existing `_unset_advanced_window_callbacks()` and drops the four callback refs (as Gameplay does).
- Deleted `_on_tree_exited()`.

### 3. Tracked connections

- The FPS toggle (`toggled`, `pressed`), Back, Reset and the log level option (`item_selected`) go through `safe_connect()`.

### 4. Dead code

- Deleted `get_log_level_index()`.

### 5. Tests

**No test case was removed or changed.**

- **New `test/gut/test_advanced_settings_lifecycle.gd` (15 tests):**
  - ADV-01 / 02 / 03: Back through the method, the Back button's `pressed` and the JS Back callback: Options shown and popped, focus on its Advanced button, Advanced freed.
  - ADV-04: unexpected exit shows and pops Options.
  - ADV-05: Back with an empty stack closes Advanced.
  - ADV-06: two Back presses in one frame restore only one menu.
  - ADV-07: Godot Back plus the JS Back callback (`window.advancedBackPressed`) in one frame restore only one menu.
  - ADV-08: a freed entry above Options is skipped; Options shown and focused.
  - ADV-09: after Advanced leaves the tree (still alive), none of the five signals targets it, and `_tracked_connections` is empty.
  - ADV-10: on open (web doubles), the four Advanced controls are shown and the four callbacks registered.
  - ADV-11 / 12: on Back and on unexpected exit, one eval shows the five Options buttons and hides the four Advanced controls, and the four `window` callbacks are `null`.
  - ADV-13: Back with an empty stack hides the Advanced controls without showing the Options buttons, and clears the callbacks.
  - ADV-14: a previous menu without the Advanced button logs the warning once, with no engine error.
  - ADV-15: Advanced is a `SettingsMenuBase`, `get_log_level_index()` is gone, and the log level option has focus on open.
  - The web cases use an OS double that reports `web` and one JS bridge double whose `window` is a `Dictionary` and whose `create_callback()` returns the `Callable`, so a test can call `window.advancedBackPressed([])` as the page does.

### 6. Comments

- `settings_menu_base.gd`: header now says Gameplay, Audio and Advanced use the base, and Key Mapping is next.

---

## Design Decisions

- **The handler name `_on_advanced_back_button_pressed()` stays.** `test_hidden_menu_stack.gd` (HMS-09, HMS-24) calls it directly, and the JS Back callback routes to it. It is a one-line wrapper around `_go_back()`, like Audio's and Gameplay's.
- **The window callbacks are cleared in `_cleanup()`, not in the Back handler.** That gives one place for both exit paths. On Back they're now cleared when the node leaves the tree at the end of the same frame, not immediately; a second JS Back in that frame is ignored by the base's double-press guard (ADV-07).
- **The opening overlay setup is unchanged.** It shows the four controls and sets the FPS checkbox in one eval, with an `if (fpsEl)` guard. Moving it to `update_web_overlays()` would drop that guard and add a second eval, and the issue asks to keep it as is.
- **`_on_previous_menu_restored()` keeps the path lookup.** Options has no `grab_focus_on_advanced_settings_button()`, and adding one is the kind of change #1100 makes for every menu at once.

**Behavior changes to expect** (logs and web overlay only; nothing the player sees outside the HTML test overlay):

- A second Back press (or Godot + overlay Back in one frame) is ignored.
- On web, the unexpected exit hides the Advanced controls even when no menu is left to restore (the old code skipped the eval then).
- On Back, the base also sends a second eval that hides the four Advanced controls again, from its teardown. It's harmless and the same for Gameplay (existing base behavior, not changed here).
- Log lines: "Advanced Back button pressed." is now "Advanced Settings: Back button pressed." (from the base), and the unexpected-exit WARNING is now a DEBUG line. No test reads either line.

---

## Verification

Run locally with Godot 4.7.1-stable, GUT 9.7.1 and gdUnit4 v6.2.0, set up as `gut_tests.yml` and `gdunit4_tests.yml` do. `gdlint ./scripts` and `gdformat --check ./scripts` as in CI.

| State                                         | Result                                                                                            |
|-----------------------------------------------|---------------------------------------------------------------------------------------------------|
| `main` (`186c7b4`), full GUT suite            | 1,328/1,328 (123 scripts, 16,465 asserts)                                                         |
| `main`, new ADV suite                         | 6/15: ADV-01 to 05 and 08 pass (confirm-first point 2); the other 9 fail as expected (see above)  |
| `a0880ff`, ADV suite                          | 15/15                                                                                             |
| `a0880ff`, full GUT suite                     | 1,343/1,343 (124 scripts, 16,544 asserts)                                                         |
| `a0880ff`, full gdUnit4 suite                 | 170/170, including `test_fps_settings_integration.gd` (Reset binding, FPS toggle, initial state)  |
| `gdlint` / `gdformat --check` (`./scripts`)   | Pass (the new test file is also `gdformat`-clean)                                                 |

- **Breaking the new code on purpose** (local copy, undone after each run) shows the ADV suite catches it:

| Change                                                         | Fails                      |
|----------------------------------------------------------------|----------------------------|
| `_cleanup()` doesn't call `_unset_advanced_window_callbacks()` | ADV-11, 12, 13             |
| Back clears `_intentional_exit` before `_go_back()`            | ADV-06, 07                 |
| `_on_previous_menu_restored()` emptied                         | ADV-01, 02, 03, 08, 14     |
| `item_selected` connected without tracking                     | ADV-09                     |
| `get_node()` instead of `get_node_or_null()`                   | ADV-06, 07, 14             |
| `_get_overlay_ids()` returns `[]`                              | ADV-11, 12, 13             |

- **Not run locally:** Playwright (the Advanced, FPS and log level flows, `back_flow_test.py`, `no_error_logs_test.py`) and the benchmark; both run in CI on the PR. The manual itch.io check is still to do.

---

## Known Limitations / Follow-ups

- **CI, bot reviews and the manual itch.io check** are still to do once the PR is opened: open and close Advanced from the main menu and the pause menu; focus returns to the Advanced button, and log level and FPS still work.
- **Line count:** the issue expected about 100 fewer lines. The file went from 436 to 390 lines (127 removed, 82 added); the hook overrides and their doc comments take up most of the added lines.
- **The JS argument validator bug in `_on_change_log_level_js()`** (the `and` chain around `first_arg`) is unchanged: deferred to the JS separation work, as the issue says.
- **Next in #621:** #1181 (Key Mapping onto `SettingsMenuBase`), then #1183 (shared loader).

---

## Reviewer's Guide

### File-Level Changes

| Change          | Details                                                                                                                                                                                                      | Files                                                                       |
|-----------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------|
| Advanced menu.  | <ul><li>Extends `SettingsMenuBase`; tracked connections; base Back / teardown; focus and overlay hooks.</li><li>`_cleanup()` clears the window callbacks.</li><li>`get_log_level_index()` removed.</li></ul> | `scripts/ui/menus/advanced_settings.gd`                                     |
| Comments.       | <ul><li>Base header lists Advanced.</li></ul>                                                                                                                                                                | `scripts/ui/menus/settings_menu_base.gd`                                    |
| GUT tests.      | <ul><li>New ADV suite (15).</li></ul>                                                                                                                                                                        | `test/gut/test_advanced_settings_lifecycle.gd`                              |
| Milestone note. | <ul><li>This note.</li></ul>                                                                                                                                                                                 | `files/docs/milestones/27/Part_31_Advanced_settings_on_SettingsMenuBase.md` |

### Assessment against linked issues

| Issue                                                   | Objective                                                                                       | Addressed | Explanation                                                               |
|---------------------------------------------------------|-------------------------------------------------------------------------------------------------|-----------|---------------------------------------------------------------------------|
| <https://github.com/ikostan/SkyLockAssault/issues/1182> | The confirm-first results are recorded on the PR                                                | ✅        | Confirm-first results.                                                    |
| <https://github.com/ikostan/SkyLockAssault/issues/1182> | `advanced_settings.gd` extends `SettingsMenuBase`, no duplicated exit, overlay or teardown code | ✅        | Key Changes 1-3.                                                          |
| <https://github.com/ikostan/SkyLockAssault/issues/1182> | `get_log_level_index()` is gone                                                                 | ✅        | Key Change 4; ADV-15.                                                     |
| <https://github.com/ikostan/SkyLockAssault/issues/1182> | Log level, FPS and Reset behave as before                                                       | ✅        | Full GUT and gdUnit4 suites; Playwright and the manual check still to do. |
| <https://github.com/ikostan/SkyLockAssault/issues/1182> | All GUT, Playwright and lint jobs pass, with no test cases removed                              | ⏳        | GUT, gdUnit4 and lint pass locally; Playwright runs in CI on the PR.      |
| <https://github.com/ikostan/SkyLockAssault/issues/1182> | The PR's milestone note is added under `files/docs/milestones/`                                 | ✅        | This note.                                                                |

---

## Contributors

### Human contribution (@ikostan)

- Filed #1182 from the #621 (Region 6) review, with the confirm-first steps, the implementation plan and the test list.
- Picked #1182 as the next PR.

### Bots / AI contributions

- **@claude (Opus 5.5)**
  - **Confirm-first**
    - Traced every way Advanced is opened (Options only).
    - Wrote the ADV suite and ran it against the old code: today's Back and unexpected-exit behavior pinned (ADV-01 to 05, 08), and found that a missing Advanced button raised an engine error and that the old typed `js_window` blocked test doubles.
    - Found the moved line numbers.
  - **Implementation**
    - Moved `advanced_settings.gd` onto `SettingsMenuBase` (`a0880ff`).
  - **Verification**
    - Ran the full GUT and gdUnit4 suites, `gdlint` and `gdformat`, and broke the new code six ways to confirm the ADV suite fails each time.
    - Wrote this note.
