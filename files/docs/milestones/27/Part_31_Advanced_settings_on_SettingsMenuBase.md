<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# Advanced settings on SettingsMenuBase

---

## PR Summary

**Title:** Move advanced settings onto settingsmenubase  
**PR:** [#1282](https://github.com/ikostan/SkyLockAssault/pull/1282)  
**Branch:** `move-advanced-settings-onto-settingsmenubase` → `main`  
**Author:** @ikostan  
**Resolves:**

- [#1182 – [FEATURE] Move Advanced settings onto SettingsMenuBase](https://github.com/ikostan/SkyLockAssault/issues/1182)

**Milestone:** Milestone 27: Audio feedback fixes, architecture refactor & performance validation  
**Labels:** `refactoring`, `menu`, `documentation`, `CI/CD`, `dependabot` (the last three come from the `main` merge, `a2a0a47`)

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

The review found three timing gaps on web between Back and the deferred free (see Review). They're fixed. For every menu on the base, teardown also no longer repeats the overlay swap after Back.

---

## Confirm-first results

Both points were checked against `main` (`186c7b4`) before any code changed. Point 2 uses the new GUT suite (Key Change 6), run first against the old code.

- **1. Only Options opens Advanced: confirmed.**
  - The only production reference to `advanced_settings.tscn` is the `advanced_scene` preload in `options_menu.gd:26`. No `.tscn` instances it, and `GamePaths` has no constant for it.
  - Both ways in (the Advanced button and the JS callback `_on_advanced_pressed_js()`, `options_menu.gd:315`) go through `_on_advanced_settings_button_pressed()` → `_open_sub_menu()` (`options_menu.gd:442` → `:408-427`), which pushes Options onto `hidden_menus`.
  - The other files that load the scene are tests (`test_hidden_menu_stack.gd`, `test_fps_settings_integration.gd`, the two navigation regression suites).
- **2. Current exit behavior: confirmed.** ADV-01 to ADV-05 and ADV-08 pass on the old code and on the new code, unchanged:
  - Back (Godot method, Back button `pressed`, JS Back callback): Options shown, Options popped, focus back on its Advanced button, Advanced freed.
  - Unexpected exit: Options shown and popped. **Focus isn't restored on this path, before or after** (the base calls `_on_previous_menu_restored()` on Back only, like the old code).
  - Back with an empty stack: Advanced closes with no error.
  - A freed entry above Options is skipped (already true since #1211's `Globals.pop_hidden_menu()`).
- **Callback cleanup: confirmed on the old code in a real browser** (added after Sourcery's review).
  - GUT can't reach it: the old `js_window` is typed `JavaScriptObject`, an abstract native class, so no test double fits that type (`Invalid cast`), and off web the four callbacks are never registered.
  - So it was checked with Playwright PW-CB-05 (Key Change 6) on a local `Web_thread_off` build of `main` (`186c7b4`, built like `browser_test.yml`): after Back, `changeLogLevel`, `toggleFps`, `advancedBackPressed` and `advancedResetPressed` are all `null`, and a reopened Advanced registers working ones.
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

- `_on_advanced_back_button_pressed()` (Godot Back and the JS Back callback) clears the `window` callbacks, then calls `_go_back()` (Key Change 3).
- `_get_menu_name()` returns "Advanced Settings"; `_get_initial_focus_control()` returns `log_lvl_option`; `_get_focus_controls()` returns the log level option, FPS toggle, Back and Reset; `_grab_initial_focus()` replaces the direct `ensure_initial_focus()` call.
- `_on_previous_menu_restored()` keeps the focus on Options' Advanced button, now with `get_node_or_null()` (path in `OPTIONS_ADVANCED_BUTTON_PATH`), so a missing button logs the warning without an engine error. Replacing the path lookup is #1100.
- `_get_overlay_ids()` returns `ADVANCED_OVERLAY_IDS` (`log-level-select`, `advanced-back-button`, `advanced-reset-button`, `fps-toggle`). The base shows the five Options buttons and hides these four in one eval, which replaces both hand-written `eval()` blocks.
- `_cleanup()` calls `_unset_advanced_window_callbacks()` and drops the four callback refs (as Gameplay does).
- Deleted `_on_tree_exited()`.

### 3. Window callbacks on web (review fixes)

- **Cleared at the start of Back** (`04073d8`): the Back handler calls `_unset_advanced_window_callbacks()` before `_go_back()`, so no log level, FPS or Reset call can reach the closing menu between Back and the deferred free.
- **Owner check** (`ea79ac5`): `static var _window_callback_owner_id` is set after the four callbacks are registered. `_unset_advanced_window_callbacks()` clears the `window` slots only while this menu still owns them, then resets the ID to `0`. A closing or stale Advanced can't clear a newer one's callbacks. Same pattern as `key_mapping.gd` (#1166).
- The refs are still dropped in `_cleanup()`, at tree exit, never in the Back handler (Design Decisions).

### 4. Base teardown (`settings_menu_base.gd`, review fix)

- `_teardown()` returns right after `_cleanup()` and the signal disconnects when the exit came through Back (`97607d7`). `_go_back()` has already restored the menu and swapped the overlays, and repeating the hide could hide a replacement menu's overlay. This applies to every menu on the base (Gameplay, Audio, Advanced).
- Header comment: Gameplay, Audio and Advanced use the base, and Key Mapping is next (`35a171a`).

### 5. Tracked connections and dead code

- The FPS toggle (`toggled`, `pressed`), Back, Reset and the log level option (`item_selected`) go through `safe_connect()`.
- Deleted `get_log_level_index()`.

### 6. Tests

**No test case was removed.** ADV-07, ADV-11 to 13 and GS-EXIT-02 were rewritten during review, to check the stricter behavior. CodeRabbit added ADV-21 to 23 (`4b6c3d8`); its additions are marked *(CodeRabbit)*.

- **New `test/gut/test_advanced_settings_lifecycle.gd` (23 tests; ADV-21 and ADV-23 run on both exit paths):**
  - ADV-01 / 02 / 03: Back through the method, the Back button's `pressed` and the JS Back callback: Options shown and popped, focus on its Advanced button, Advanced freed.
  - ADV-04: unexpected exit shows and pops Options.
  - ADV-05: Back with an empty stack closes Advanced.
  - ADV-06: two Back presses in one frame restore only one menu.
  - ADV-07: Godot Back clears the JS Back callback, and a JS Back already in flight still restores only one menu (rewritten, `04073d8`).
  - ADV-08: a freed entry above Options is skipped; Options shown and focused.
  - ADV-09: after Advanced leaves the tree (still alive), none of the five signals targets it, and `_tracked_connections` is empty.
  - ADV-10: on open (web doubles), the four Advanced controls are shown and the four callbacks registered.
  - ADV-11 / 12: on Back and on unexpected exit, the five Options buttons end up shown (each by exactly one eval), the four Advanced controls hidden, and the four `window` callbacks `null`.
  - ADV-13: Back with an empty stack hides the Advanced controls, touches no Options button, and clears the callbacks.
  - ADV-14: a previous menu without the Advanced button logs the warning once, with no engine error.
  - ADV-15: Advanced is a `SettingsMenuBase`, `get_log_level_index()` is gone, and the log level option has focus on open.
  - ADV-16: a JS Back clears the four `window` callbacks at once, while the menu is still queued for deletion (`ea79ac5`).
  - ADV-17 / 18: an older Advanced leaving the tree, after a JS Back or unexpectedly, keeps the callbacks a newer Advanced registered (`ea79ac5`).
  - ADV-19: a JS Back clears the `window` slots but keeps the refs during its own call (`ea79ac5`).
  - ADV-20: JS Back, then Advanced reopened before the old one is freed: the old menu's teardown leaves the new overlay shown (`97607d7`).
  - ADV-21 *(CodeRabbit)*: with the bridge but no `window`, both exits still swap the overlays exactly once, with no engine error.
  - ADV-22 *(CodeRabbit)*: a Back callback captured before a reopen and fired after the replacement opened. The replacement, its callbacks and Options on the stack are left alone, and no eval is sent.
  - ADV-23 *(CodeRabbit)*: on both exit paths, leaving the tree releases all four callback refs and the `window` slots.
  - The web cases use an OS double that reports `web` and one JS bridge double whose `window` is a `Dictionary` and whose `create_callback()` returns the `Callable`, so a test can call `window.advancedBackPressed([])` as the page does.
  - ADV-11 to 13 and ADV-20 / 21 replay every recorded eval against a small DOM double (`id → display`). They compare it with Options button ids written out in the test, not with `SettingsMenuBase._build_overlay_js()` output (rewritten, `a2b65f1`).
- **`test_settings_menu_base.gd`:** SMB-16: after Back, the tree exit sends no eval and still runs `_cleanup()` once (`97607d7`).
- **`test_gameplay_settings_exit_paths.gd`:** GS-EXIT-02 rewritten. It checked the second hide eval that teardown sent after Back. It now asserts the tree exit sends no eval at all, and that Back's own swap hides the Gameplay overlays (`97607d7`).
- **Playwright, `tests/menu_window_callbacks_test.py` (2 new, `35a171a`):**
  - PW-CB-05: after Back, Advanced's four `window` callbacks are `null`, and a reopened Advanced registers working ones (`changeLogLevel` logs the change).
  - PW-CB-06: Back and reopen in one JS call; once the old instance is freed, the new one's four callbacks still work and its four overlay controls are still shown.

---

## Design Decisions

- **The handler name `_on_advanced_back_button_pressed()` stays.** `test_hidden_menu_stack.gd` (HMS-09, HMS-24) calls it directly, and the JS Back callback routes to it.
- **The `window` slots are cleared in the Back handler; the refs are dropped at tree exit.** Back can run inside `advancedBackPressed`, and a callback must not be freed during its own call (ADV-19). Clearing the slot is safe there, as Options already does.
  - Calling `_run_cleanup()` from the base's `_go_back()` (Qodo's suggestion, and the first fix tried) was dropped for that reason. It drops the refs inside the callback for every menu, and would need Gameplay to defer its ref drop and three of its tests rewritten.
- **Ownership is tracked by instance ID, not by comparing callbacks.** Reading a `window` slot back returns a new `JavaScriptObject` wrapper, so a comparison never matches on real web (same reason as in `key_mapping.gd`, #1166).
- **Teardown skips the overlay swap after Back, instead of checking overlay ownership.** `_go_back()` already did the swap, so the repeat only ever re-hid controls. Dropping it fixes the replacement case for every menu with one early return.
- **The overlay tests don't build their expected JS with the code under test.** They replay the evals against a DOM double, so a broken overlay builder fails them. The builder-based versions passed with a broken builder (see Verification).
- **The opening overlay setup is unchanged.** It shows the four controls and sets the FPS checkbox in one eval, with an `if (fpsEl)` guard. Moving it to `update_web_overlays()` would drop that guard and add a second eval, and the issue asks to keep it as is.
- **`_on_previous_menu_restored()` keeps the path lookup.** Options has no `grab_focus_on_advanced_settings_button()`, and adding one is the kind of change #1100 makes for every menu at once.

**Behavior changes to expect** (logs and web overlay only; nothing the player sees outside the HTML test overlay):

- A second Back press (or Godot + overlay Back in one frame) is ignored.
- On web, the unexpected exit hides the Advanced controls even when no menu is left to restore (the old code skipped the eval then).
- On Back, every menu on the base sends one overlay eval instead of two: teardown no longer repeats the hide.
- Log lines: "Advanced Back button pressed." is now "Advanced Settings: Back button pressed." (from the base), and the unexpected-exit WARNING is now a DEBUG line. No test reads either line.

---

## Verification

Run locally with Godot 4.7.1-stable, GUT 9.7.1 and gdUnit4 v6.2.0, set up as `gut_tests.yml` and `gdunit4_tests.yml` do. `gdlint ./scripts` and `gdformat --check ./scripts` as in CI. Playwright ran locally against `Web_thread_off` builds made as in `browser_test.yml` (Godot 4.7.1 web templates, CI flag and test salt injected).

| State                                                 | Result                                                                                                  |
|-------------------------------------------------------|---------------------------------------------------------------------------------------------------------|
| `main` (`186c7b4`), full GUT suite                    | 1,328/1,328 (123 scripts, 16,465 asserts)                                                               |
| `main`, first ADV suite (15)                          | 6/15: ADV-01 to 05 and 08 pass (confirm-first point 2); the other 9 fail as expected (Confirm-first)    |
| `e956da8` (first PR commit), full GUT / gdUnit4       | 1,343/1,343; gdUnit4 170/170, including `test_fps_settings_integration.gd` (Reset, FPS toggle)          |
| `4b6c3d8` (all code and GUT changes), ADV suite       | 23/23                                                                                                   |
| `4b6c3d8`, full GUT suite                             | 1,352/1,352 (124 scripts, 16,693 asserts)                                                               |
| `main`, Playwright `menu_window_callbacks_test.py`    | 6/6: the old code cleared the four callbacks too (PW-CB-05), and passed the same-call reopen (PW-CB-06) |
| `e956da8`, PW-CB-05 / 06                              | PW-CB-06 fails: the reopened menu's four callbacks are all `null` after the old one's teardown          |
| `97607d7`, Playwright `menu_window_callbacks_test.py` | 6/6                                                                                                     |
| CI on `4b6c3d8`                                       | All green: GUT, gdUnit4, lint, both Browser shards, both Benchmark runs                                 |
| CI on `0a55f36` (adds PW-CB-05 / 06)                  | GUT, gdUnit4, lint and both Browser shards green; Benchmark still running when this note was written    |
| `gdlint` / `gdformat --check` (`./scripts`)           | Pass                                                                                                    |

**Breaking the code on purpose** (on `4b6c3d8`, local copy, undone after each run) shows the suites catch it:

| Change                                                          | Fails                              |
|-----------------------------------------------------------------|------------------------------------|
| `_cleanup()` doesn't call `_unset_advanced_window_callbacks()`  | ADV-12, 23                         |
| Back handler doesn't clear the `window` slots first             | ADV-07, 16, 19                     |
| No owner check in `_unset_advanced_window_callbacks()`          | ADV-17, 18, 22                     |
| `_cleanup()` keeps the four callback refs                       | ADV-23                             |
| Back clears `_intentional_exit` before `_go_back()`             | ADV-06, 07, 22                     |
| `_on_previous_menu_restored()` emptied                          | ADV-01, 02, 03, 08, 14             |
| `item_selected` connected without tracking                      | ADV-09                             |
| `get_node()` instead of `get_node_or_null()`                    | ADV-06, 07, 14                     |
| `_get_overlay_ids()` returns `[]`                               | ADV-11, 12, 13, 21                 |
| Teardown repeats the overlay swap after Back (`97607d7` undone) | ADV-20, 21, 22; SMB-16; GS-EXIT-02 |
| Overlay swap skipped when there's no `window`                   | ADV-21                             |
| Overlay builder writes `none` for shown elements                | ADV-11, 12, 21                     |
| Overlay builder drops the last shown element                    | ADV-11, 12, 21                     |
| Overlay builder writes `block` for hidden elements              | ADV-11, 12, 13, 21                 |

With the builder broken, the builder-based ADV-11 to 13 from `e956da8` still passed (19/19 at the time). The DOM-double versions fail.

---

## Review

| Reviewer   | Finding                                                                                                                                 | Outcome                                                                                                                             |
|------------|-----------------------------------------------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------|
| Sourcery   | Medium: settings change after Back. The `window` callbacks stayed set until the deferred free, so a JS call could still change settings | Fixed (`04073d8`): cleared at the start of Back. ADV-16.                                                                            |
| Sourcery   | Medium: old exit clears new callbacks. A closing Advanced cleared the `window` slots a reopened one had set                             | Fixed (`ea79ac5`) with an owner instance ID, not the suggested callback comparison (it never matches on web). ADV-17, 18, PW-CB-06. |
| Sourcery   | Medium: incorrect overlay swap goes unnoticed. ADV-11 to 13 built their expected JS with the builder under test                         | Fixed (`a2b65f1`): DOM double with independent ids.                                                                                 |
| Sourcery   | Medium: old callback cleanup unverified. The note said it was checked on the new code only                                              | Fixed (`35a171a`): PW-CB-05 run on a `main` web build (Confirm-first).                                                              |
| Sourcery   | Low: the note claims a header change that wasn't made                                                                                   | Fixed (`35a171a`): header updated.                                                                                                  |
| Sourcery   | Linked-issue check at `97607d7`: 6 of 9 #1182 requirements met, 1 partly met (callback cleanup on the old code), 2 to check by hand     | The partly met one is now met (PW-CB-05). Playwright and the benchmark passed in CI; the itch.io check is still to do.              |
| CodeRabbit | Minor: queued cleanup can detach a reopened Advanced's callbacks and hide its overlay                                                   | Callbacks: already fixed (`ea79ac5`). Overlay: fixed (`97607d7`), teardown skips the swap after Back. ADV-20, SMB-16.               |
| CodeRabbit | Generated unit tests (`4b6c3d8`): ADV-21 to 23                                                                                          | All kept (formatting fixed). Each one fails when the code it covers is broken (Verification).                                       |
| Qodo       | High: ADV-07 expected the JS Back callback to be `null` right after Back, which the code didn't do yet                                  | Resolved by `ea79ac5` (Qodo marked it resolved). Its suggested fix, cleanup inside `_go_back()`, was not used (Design Decisions).   |
| DeepSource | Static analysis (Python, JavaScript); Autofix formatted `menu_window_callbacks_test.py` with Black and isort (`dfc3b3f`)                | No issues reported.                                                                                                                 |

---

## Known Limitations / Follow-ups

- **Manual itch.io check** is still to do: open and close Advanced from the main menu and the pause menu; focus returns to the Advanced button, and log level and FPS still work.
- **PR description** is still the empty template. Fill it from this note and add `Closes #1182` before merging, or merging won't close #1182.
- **Gameplay has the same two callback gaps** (no early clear on Back, no owner check): #1283, Milestone 29.
- **`test_audio_settings_lifecycle.gd` (ASL-11 to 13)** still builds its expected overlay JS with the base builder, like ADV-11 to 13 did before `a2b65f1`. Not filed yet.
- **Line count:** the issue expected about 100 fewer lines. The file went from 436 to 407 lines (126 removed, 96 added); the hook overrides, the owner check and their doc comments take up most of the added lines.
- **The JS argument validator bug in `_on_change_log_level_js()`** (the `and` chain around `first_arg`) is unchanged: deferred to the JS separation work, as the issue says.
- **Next in #621:** #1181 (Key Mapping onto `SettingsMenuBase`), then #1183 (shared loader).

---

## Reviewer's Guide

### File-Level Changes

| Change          | Details                                                                                                                                                                                                                                                 | Files                                                                                                                                  |
|-----------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------|
| Advanced menu.  | <ul><li>Extends `SettingsMenuBase`; tracked connections; base Back / teardown; focus and overlay hooks.</li><li>Back clears the `window` callbacks first; owner check; refs dropped in `_cleanup()`.</li><li>`get_log_level_index()` removed.</li></ul> | `scripts/ui/menus/advanced_settings.gd`                                                                                                |
| Base menu.      | <ul><li>Teardown skips the overlay swap after Back (all menus on the base).</li><li>Header lists Advanced.</li></ul>                                                                                                                                    | `scripts/ui/menus/settings_menu_base.gd`                                                                                               |
| GUT tests.      | <ul><li>New ADV suite (23, 3 from CodeRabbit).</li><li>SMB-16.</li><li>GS-EXIT-02 rewritten.</li></ul>                                                                                                                                                  | `test/gut/test_advanced_settings_lifecycle.gd`, `test/gut/test_settings_menu_base.gd`, `test/gut/test_gameplay_settings_exit_paths.gd` |
| Playwright.     | <ul><li>PW-CB-05 / 06: Advanced callbacks after Back and after a same-call reopen.</li></ul>                                                                                                                                                            | `tests/menu_window_callbacks_test.py`                                                                                                  |
| Milestone note. | <ul><li>This note.</li></ul>                                                                                                                                                                                                                            | `files/docs/milestones/27/Part_31_Advanced_settings_on_SettingsMenuBase.md`                                                            |
| From `main`.    | <ul><li>Merged in `a2a0a47` (#1277, #1280, #1281); not part of this change.</li></ul>                                                                                                                                                                   | `.github/workflows/lint_readme.yml`, `scripts/core/settings.gd`, `scripts/ui/components/input_remap_button.gd`                         |

### Assessment against linked issues

| Issue                                                   | Objective                                                                                       | Addressed | Explanation                                                                   |
|---------------------------------------------------------|-------------------------------------------------------------------------------------------------|-----------|-------------------------------------------------------------------------------|
| <https://github.com/ikostan/SkyLockAssault/issues/1182> | The confirm-first results are recorded on the PR                                                | ✅        | Confirm-first results, including callback cleanup on the old code (PW-CB-05). |
| <https://github.com/ikostan/SkyLockAssault/issues/1182> | `advanced_settings.gd` extends `SettingsMenuBase`, no duplicated exit, overlay or teardown code | ✅        | Key Changes 1-5.                                                              |
| <https://github.com/ikostan/SkyLockAssault/issues/1182> | `get_log_level_index()` is gone                                                                 | ✅        | Key Change 5; ADV-15.                                                         |
| <https://github.com/ikostan/SkyLockAssault/issues/1182> | Log level, FPS and Reset behave as before                                                       | ⏳        | GUT, gdUnit4 and Playwright pass; the manual itch.io check is still to do.    |
| <https://github.com/ikostan/SkyLockAssault/issues/1182> | All GUT, Playwright and lint jobs pass, with no test cases removed                              | ✅        | CI green on `4b6c3d8`; no test case removed (Key Change 6).                   |
| <https://github.com/ikostan/SkyLockAssault/issues/1182> | The PR's milestone note is added under `files/docs/milestones/`                                 | ✅        | This note.                                                                    |

---

## Contributors

### Human contribution (@ikostan)

- Filed #1182 from the #621 (Region 6) review, with the confirm-first steps, the implementation plan and the test list.
- Picked #1182 as the next PR, opened #1282, and applied the review fixes (`04073d8`, `ea79ac5`, `a2b65f1`, `97607d7`, `35a171a`).
- Asked for #1283 (the Gameplay follow-up).

### Bots / AI contributions

- **@claude (Opus 5.5)**
  - **Confirm-first**
    - Wrote the ADV suite and ran it against the old code: today's Back and unexpected-exit behavior pinned (ADV-01 to 05, 08). Found that a missing Advanced button raised an engine error, and that the old typed `js_window` blocked test doubles.
    - Built `main` for web and ran PW-CB-05 against it, to confirm the old callback cleanup in a browser.
  - **Review fixes**
    - Wrote the fixes and tests for the Sourcery, CodeRabbit and Qodo findings (Review). Dropped the first fix tried (cleanup inside `_go_back()`) after finding it freed the JS Back callback during its own call.
    - Wrote PW-CB-05 / 06 and ran them on three web builds (`main`, `e956da8`, `97607d7`).
  - **Verification**
    - Ran the full GUT and gdUnit4 suites, `gdlint` and `gdformat`.
    - Reviewed CodeRabbit's ADV-21 to 23: ran them, and broke the code each one covers to confirm it fails. Broke the code 14 ways in all (Verification).
- **@sourcery-ai**
  - Posted a reviewer's guide, 5 review findings (4 Medium, 1 Low; all fixed) and a linked-issue check (6 of 9 met at `97607d7`).
- **@coderabbitai**
  - Found the queued-teardown overlay gap (fixed in `97607d7`).
  - Generated ADV-21 to 23 (`4b6c3d8`): exits without a `window`, a delayed Back after a reopen, and callback release on detach.
- **@qodo-code-review**
  - Posted a PR summary and 1 High finding on ADV-07, resolved by `ea79ac5`.
- **@deepsource-io**
  - Static analysis (Python, JavaScript): no issues. Autofix formatted the Playwright test with Black and isort (`dfc3b3f`).
