<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# Key Mapping on SettingsMenuBase

---

## PR Summary

**Title:** Move Key Mapping onto SettingsMenuBase  
**PR:** [#1345](https://github.com/ikostan/SkyLockAssault/pull/1345)  
**Branch:** `move-key-mapping-onto-settingsmenubase` → `main`  
**Author:** @ikostan  
**Resolves:**

- [#1181 – [FEATURE] Move Key Mapping onto SettingsMenuBase](https://github.com/ikostan/SkyLockAssault/issues/1181)

**Milestone:** Milestone 27: Audio feedback fixes, architecture refactor & performance validation  
**Labels:** `refactoring`, `enhancement`, `controls`, `GUT`, `gdunit4`

### Purpose

A sub-issue of #621 (Region 6: Presentation & View Layers). It covers the Key Mapping part of the finding "Three settings sub-menus don't use `SettingsMenuBase`" and the "triple `call_deferred`" finding. With it, every settings sub-menu (Gameplay, Audio, Advanced, Key Mapping) uses the base.

`key_mapping.gd` extended `CanvasLayer` and kept its own copies of what `SettingsMenuBase` already does:

| Duplicated piece | Key Mapping before                                                                  | Now                                                                   |
|------------------|-------------------------------------------------------------------------------------|-----------------------------------------------------------------------|
| Back path        | `_on_controls_back_button_pressed()` popped the stack and swapped overlays itself   | `_go_back()`                                                          |
| Unexpected exit  | `_exit_tree()` cleared the JS callback but left the opener hidden                   | Base `_teardown()` restores the opener                                |
| Setup            | Own `process_mode` and `_intentional_exit`                                          | Base `_ready()`                                                       |
| Focus            | Own `_grab_initial_focus()`, same name as the base's                                | `_get_initial_focus_control()` / `_get_focus_controls()`              |
| Web overlay      | Hand-written `eval()` calls on open, on Back and on exit                            | `update_web_overlays()`, `_get_overlay_ids()`, `_get_previous_menu_overlay_ids()` |
| Signal cleanup   | Back, Reset and the conflict dialog connected by hand, never disconnected           | `safe_connect()`, disconnected on teardown                            |
| Start focus      | `call_deferred("call_deferred", "call_deferred", "grab_focus")`                     | One `call_deferred("grab_focus")`                                     |

For the player: an unexpected exit (Key Mapping removed without Back) now shows the menu that opened it, instead of leaving no visible menu. Remapping, conflicts, Reset and the device toggles behave as before.

---

## Confirm-first results

All three points were checked against `main` (`e839850`) before any code changed.

- **1. Root type: Audio (`Control` root) does not draw above the HUD. Key Mapping keeps its `CanvasLayer` root, and the script moves to a `Control` child.**
  - Checked by rendering, not by reasoning alone: a small probe script loaded `main_scene.tscn`, showed a HUD message ("SOME CRITICAL CONTROLS ARE UNBOUND"), paused the tree, opened Audio, and saved a screenshot (Godot 4.7.1, OpenGL 3 under Xvfb). It then did the same with Key Mapping. The probe was not committed.
  - Audio is drawn on the default canvas (layer 0), so the HUD `CanvasLayer` (layer 1, `main_scene.tscn` `HUD/MessageLabel`) draws **over** it: the message text sits on top of the Audio panel. Key Mapping's `CanvasLayer` root is on layer 1 too and is added later, so its panel covers the message.
  - This matters for Key Mapping in particular: the HUD message it would sit under is the unbound-controls warning that sends the player to Key Mapping.
  - Audio, Gameplay and Advanced have the same draw-order gap today (Known Limitations).
- **2. Both openers: confirmed, there are only two.**
  - Options: the Key Mapping button and the JS `controlsPressed` callback (`options_menu.gd:349`) both go through `_on_key_mapping_button_pressed()` → `_open_sub_menu()` (`options_menu.gd:437` → `:408-423`).
  - The main menu's "Unbound Controls" dialog: `Globals.load_key_mapping(ui_panel)` (`main_menu.gd:224`, `globals.gd:288-308`), which returns to the main menu.
  - The other production references are the `key_mapping_scene` setting (`default_settings.tres`, `globals.gd:142`) and `GamePaths.KEY_MAPPING_SCENE`; neither opens the menu on its own.
- **3. Web overlay on the main menu path: no bug today.** After the dialog path's Back, no Options button is shown. #1165 already gated the five Options buttons on "Back returned to `OptionsMenu`", and KM-WEB-04 passed on `main`. The new code keeps that behavior (KMB-09).
- **The issue's line numbers had moved** (#1165 and #1166 changed the file after the issue was written): the Back handler was at `:182-251`, the overlay code at `:75-85` and `:227-248`, `_exit_tree()` at `:257-266`, and `_grab_initial_focus()` at `:308-319`. The triple `call_deferred` was at `:222`, and the opener in `main_menu.gd` at `:224`.
- **Baseline on `main`:** full GUT suite 1,371/1,371 (125 scripts, 16,782 asserts).

---

## Key Changes

### 1. Scene: `CanvasLayer` root, script on a `Control` child (`key_mapping_menu.tscn`)

- The root `KeyMappingMenu` stays a `CanvasLayer` with no script (confirm-first point 1).
- New full-screen child `KeyMapping` (`Control`, anchors full rect, `mouse_filter = IGNORE`) carries `key_mapping.gd`. `Panel` and everything below it moved under it, so every `$Panel/...` path in the script is unchanged, and the panel stays centered.
- The two device toggle connections now target `KeyMapping`.
- `globals.gd` is unchanged: `load_key_mapping()` still instantiates a `CanvasLayer`.

### 2. Extend the base (`key_mapping.gd`)

- `extends SettingsMenuBase`, with `super()` first in `_ready()`.
- Removed the local `_intentional_exit`, `process_mode`, `_grab_initial_focus()`, `_exit_tree()`, and the local `js_window`, `os_wrapper` and `js_bridge_wrapper` (the base declares them).
- The opening overlay `eval()` is now `update_web_overlays(KEY_MAPPING_OVERLAY_IDS, [])`, which sends the same statement.

### 3. Base exit path and hooks

- `_on_controls_back_button_pressed()` (Godot Back and the JS Back callback) clears the `window` callback, then calls `_go_back()`. Same order as Advanced.
- `_get_menu_name()` returns "Key Mapping Menu". `_get_initial_focus_control()` returns `keyboard`. `_get_focus_controls()` returns the device toggles, Back, Reset and every remap button.
- `_on_previous_menu_restored()` keeps today's focus targets: Options' `grab_focus_on_key_mapping_button()`, or Start on the main menu with **one** `call_deferred("grab_focus")`. The name and path checks stay for #1100.
- `_get_overlay_ids()` returns `["controls-back-button"]` while this instance owns the `window` callback or no instance does. `_get_previous_menu_overlay_ids()` returns the five Options buttons only when the exit restored `OptionsMenu`, with the same ownership condition. Both keep the #1166 behavior when two Key Mappings are open.
- `_cleanup()` calls `_unset_key_mapping_window_callbacks()`, so `controlsBackPressed` is `null` after an unexpected exit too (#1166). The owner check and the deferred ref drop are unchanged.
- `_get_node_to_free()` returns the `CanvasLayer` root (Key Change 4), and falls back to the menu node when it has no `CanvasLayer` owner.

### 4. New base hook (`settings_menu_base.gd`)

- `_go_back()` now frees `_get_node_to_free()` instead of calling `queue_free()` on itself. The default returns `self`, so Gameplay, Audio and Advanced behave as before.
- Without it, Back on Key Mapping would free only the `Control` child and leave an empty `CanvasLayer` under `/root` each time.
- Header comment: all four settings menus use the base; the hook list includes `_get_previous_menu_overlay_ids` and `_get_node_to_free`.

### 5. Tracked connections

- Back, Reset, and the conflict dialog's `confirmed` and `canceled` go through `safe_connect()`.

### 6. Tests

**No test case was removed.** 11 existing GUT suites were rewritten where the root change required it. They now add, remove and free the scene root and call menu methods on its `KeyMapping` child. No assertion was dropped or weakened.

- **`test/gut/gut_test_helper.gd`:** `GutTestHelper.key_mapping_menu_of(scene_root)` returns the `KeyMapping` node of an instanced scene.
- **Rewritten for the root change:** `test_bindings_api.gd`, `test_deduplication_on_reset.gd`, `test_device_toggle_audio_regression.gd`, `test_input_remap_esc_cancel.gd`, `test_integration_key_mapping.gd`, `test_key_mapping_menu.gd`, `test_key_mapping_menu_device_aware.gd`, `test_key_mapping_web_overlays.gd`, `test_menu_window_callbacks.gd`, `test_settings_unbound_scenarios.gd`, `test_ui_manager_input_device.gd`.
  - KM-WEB-10 / 11 check that Back queues the `CanvasLayer` root for deletion (the menu node itself is freed with it).
  - In `test_menu_window_callbacks.gd`, `_exit()` removes Key Mapping's root, like a real scene change would.
- **New `test/gut/test_key_mapping_settings_base.gd` (15 tests; KMB-14 runs once per opener).** Key Mapping is opened through its two real openers, so the stack is built in the game's order:
  - KMB-01: `CanvasLayer` root with no script; `KeyMapping` is a `SettingsMenuBase`, full screen, ignores the mouse, `PROCESS_MODE_ALWAYS`, keyboard focused; the focus list includes every remap button; `_get_node_to_free()` is the root.
  - KMB-02: Options path, Back: Options shown and popped, its Key Mapping button focused, Key Mapping and its root freed.
  - KMB-03: dialog path, Back: main menu shown, Start not focused at once, focused after one frame, `focus_entered` once; Key Mapping and its root freed.
  - KMB-04 / 05: unexpected exit restores Options, or the main menu, with focus on its Key Mapping button, or on Start (focus asserts added in review, Key Change 8).
  - KMB-06: two Back presses in one frame restore only one menu (Pause → Options → Key Mapping).
  - KMB-07: a freed entry above Options is skipped; Options focused.
  - KMB-08: web, Options path: one eval shows exactly the five Options buttons and hides `controls-back-button`.
  - KMB-09: web, dialog path: no Options button shown, `controls-back-button` hidden.
  - KMB-10: `controlsBackPressed` is `null` once Key Mapping is freed.
  - KMB-11: Back, Reset, `confirmed` and `canceled` are tracked while open and disconnected after exit.
  - KMB-12: without a `CanvasLayer` owner, `_get_node_to_free()` returns the menu node, never an unrelated parent.
  - KMB-13: Options' JS Controls callback fired twice opens one Key Mapping and pushes Options once; after an unexpected exit, Options is shown and the stack is empty (review fix, Key Change 7).
  - KMB-14 *(CodeRabbit)*: web, unexpected exit, run for both openers: the opener is shown, the stack is empty, `controlsBackPressed` is `null`, and one eval hides `controls-back-button` and shows the five Options buttons (Options path) or none (dialog path).
  - KMB-15 *(CodeRabbit)*: while Key Mapping is open, Options' Audio, Advanced and Gameplay JS openers add no sub-menu and push nothing; after Back, a new open request works and pushes Options once (Key Change 7 for the other three sub-menus).
- **`test_settings_menu_base.gd`:** SMB-17: `_go_back()` frees `_get_node_to_free()`: the menu by default, or the node a subclass returns. The probe gained an optional `free_target` override; the other SMB tests don't set it.
  - Review (Key Change 8): SMB-07 rewritten. It asserted the focus hook was not called on an unexpected exit; it now asserts the hook gets the restored menu (the mock menu is now in the tree, through a new `in_tree` option of `_push_hidden_menu()`). SMB-18 keeps the old "no hook" case for a restored menu outside the tree.

### 7. One sub-menu at a time (`options_menu.gd`, review fix)

- `_open_sub_menu()` returns early while Options is hidden behind a sub-menu it already opened.
- The DOM buttons are hidden once a sub-menu opens, but `window.controlsPressed` (and the Audio, Advanced and Gameplay callbacks) stay registered. A second call opened a second sub-menu and pushed Options twice. Then Back or an unexpected exit of one of them showed Options while the other was still open. This was already possible on `main` through Back; the base's unexpected-exit restore added a second way.
- The fix covers all four sub-menus, since they share `_open_sub_menu()`. A Back and a reopen in the same JS call still work: Back shows Options before the reopen runs (PW-CB-06 passes).

### 8. Focus after an unexpected exit (`settings_menu_base.gd`, review fix)

- `_teardown()` now calls `_on_previous_menu_restored()` after it restores the previous menu on an unexpected exit, as `_go_back()` already did on Back. Before, the restored menu was shown with no focused control, so keyboard and gamepad navigation had nothing to start from.
- Only while the restored menu is still in the tree and not queued for deletion: focus can't be taken outside the tree, e.g. during shutdown (SMB-18).
- Applies to all four menus on the base. Gameplay, Audio and Advanced had the same gap (Part 31 recorded it for Advanced). Their `_on_previous_menu_restored()` doc comments said "Back path only" and now say both exit paths; no code in them changed.

---

## Design Decisions

- **The opener is read when the menu is restored, not in `_ready()`.** The issue asked to record it in `_ready()`. But `_open_sub_menu()` adds Key Mapping to the tree before it pushes Options, so in `_ready()` the top of the stack is still the menu below Options (the main menu Panel or the pause menu). That is the same kind of menu the dialog path pushes. `_restore_previous_menu()` is overridden to note whether the restored menu is `OptionsMenu`, on both exit paths. Tried the issue's version on purpose: KMB-08 fails, because no Options button comes back (Verification).
- **A new base hook instead of overriding `_go_back()`.** `_get_node_to_free()` is six lines in the base and keeps one exit path for every menu. An override would have to call `super()` and then free the root again.
- **`_get_node_to_free()` checks for a `CanvasLayer` owner.** Freeing `get_parent()` blindly would free a test node or any other parent if the script were ever used outside its scene (KMB-12).
- **The handler name `_on_controls_back_button_pressed()` stays,** and `_unset_key_mapping_window_callbacks()` keeps its deferred ref drop. KM-WEB and WCB call both directly, and a JS Back must not free its own callback during the call (WCB-06).
- **The overlay ownership check from #1166 moved into the hooks.** The old Back handler hid `controls-back-button` and showed the Options buttons only while this instance owned the callback, or nobody did. The hooks keep that condition, so KM-WEB-08 / 09 and WCB-16 / 17 pass unchanged.
- **The full-screen `KeyMapping` node ignores the mouse,** so clicks outside the panel behave as they did with the bare `CanvasLayer` root.

**Behavior changes to expect:**

- An unexpected exit now restores the opener (Options or the main menu) and, on web, shows the Options buttons when Options comes back. The old `_exit_tree()` only cleared the callback and hid `controls-back-button`.
- Start gets focus through one deferred call instead of three nested ones. Both run before the next frame (KMB-03).
- After an unexpected exit, every menu on the base returns focus to the restored menu, as on Back (Key Change 8). Before, nothing had focus.
- Log lines: "Back (controls_back_button) button pressed in controls." is now "Key Mapping Menu: Back button pressed." (from the base), and "Back ignored: controls menu is already closing." is now "Key Mapping Menu: Back already requested - ignoring.". No test reads either line.

---

## Verification

Run locally with Godot 4.7.1-stable, GUT 9.7.1 and gdUnit4 v6.2.0, set up as `gut_tests.yml` and `gdunit4_tests.yml` do. `gdlint ./scripts` and `gdformat --check ./scripts` as in CI. Playwright ran against a local `Web_thread_off` build made as in `browser_test.yml` (Godot 4.7.1 web templates, CI flag and test salt injected, served by `serve_web_export.py`).

| State                                                           | Result                                                                 |
|-----------------------------------------------------------------|------------------------------------------------------------------------|
| `main` (`e839850`), full GUT suite                              | 1,371/1,371 (125 scripts, 16,782 asserts)                              |
| This branch, full GUT suite                                     | 1,384/1,384 (126 scripts, 16,873 asserts): 12 KMB + SMB-17 added       |
| With the Options fix (Key Change 7), full GUT suite             | 1,385/1,385 (126 scripts, 16,878 asserts): KMB-13 added               |
| With the Options fix, gdUnit4                                   | 170/170                                                                |
| With the Options fix, Playwright (every suite that calls an Options JS opener, plus `no_error_logs_test.py`) | 16/16 |
| With the focus fix (Key Change 8), full GUT suite               | 1,386/1,386 (126 scripts, 16,882 asserts): SMB-18 added; same engine-error lines in the log as before |
| With the focus fix, gdUnit4                                     | 170/170                                                                |
| With the focus fix, Playwright (same 16 tests)                  | 16/16                                                                  |
| With CodeRabbit's KMB-14 / 15 (`66026cd`) and `301925b6`, full GUT suite | 1,388/1,388 (126 scripts, 16,917 asserts)                     |
| Test names on `main` missing from this branch                   | None                                                                   |
| gdUnit4 (`test/gdunit4`)                                        | 170/170                                                                |
| Playwright `back_flow_test.py`, `no_error_logs_test.py`         | 3/3, including BACK-06 (Options → Controls → Back restores the five Options buttons) |
| Desktop benchmark (`run_desktop.py`, 1 run), scenario unchanged | Valid run; no frame over 25 ms                                         |
| `gdlint` / `gdformat --check` (`./scripts`)                     | Pass                                                                   |
| Render probe after the change                                   | Same layout as before; Key Mapping still covers the HUD message        |

**Breaking the code on purpose** (local copy, undone after each run) shows the new tests catch it:

| Change                                                                  | Fails            |
|-------------------------------------------------------------------------|------------------|
| Options buttons shown on every Back (no "restored Options" check)       | KMB-09           |
| `_get_node_to_free()` returns `self` (Back frees only the child)        | KMB-01, 02, 03   |
| Opener recorded in `_ready()` from the stack top (the issue's approach) | KMB-08           |
| No early return in `_open_sub_menu()` (the PR's first commit)           | KMB-13           |
| Teardown doesn't call `_on_previous_menu_restored()` (`e01638a`)        | KMB-04, 05; SMB-07 |
| Focus hook called for a restored menu outside the tree                  | SMB-18           |
| No early return in `_open_sub_menu()`, rerun with CodeRabbit's tests    | KMB-13, 15       |
| Teardown skips the overlay swap on an unexpected exit                   | KMB-14; SMB-07, 09, 14 |
| Options buttons shown on every exit (no "restored Options" check)       | KMB-09, 14       |
| `_cleanup()` doesn't clear `controlsBackPressed`                        | KMB-14           |

---

## Review

| Reviewer | Finding | Outcome |
|----------|---------|---------|
| Sourcery | Medium: duplicate opens corrupt the menu stack. Options' `controlsPressed` fired twice opened two Key Mappings and pushed Options twice; an unexpected exit of the older one then showed Options under the newer one | Fixed (Key Change 7): Options ignores open requests while a sub-menu covers it. KMB-13. |
| Sourcery | Medium: restored menu loses focus. After an unexpected exit, `_teardown()` restored the opener without calling `_on_previous_menu_restored()` | Fixed (Key Change 8) in the base, for all four menus. KMB-04, 05; SMB-07, 18. |
| Sourcery | Linked-issue check: 8 of 10 #1181 requirements met at `8cfdab6` (the PR description lacked the confirm-first results); for #621, 5 of 6 at `e01638a` and 4 of 6 at `3e54b2e` | PR description filled in, with the confirm-first results and `Closes #1181`. #621 rows 2 (state boundaries) and 3 (layout cost) are out of scope here: #621 sends them to #1100, and to #1180, which fixed the real cost (Audio's per-frame `_process()`). |
| CodeRabbit | Generated tests (`66026cd`): KMB-14 / 15 | Both kept. Each fails when the code it covers is broken (Verification). |

---

## Known Limitations / Follow-ups

- **Manual itch.io check** is still to do: open Key Mapping from Options on the main menu, from Options during a game, and from the "Unbound Controls" dialog. Each time it should draw above everything, and Back should return to the right menu with focus.
- **Audio, Gameplay and Advanced draw under the HUD message** (`Control` roots on layer 0, confirm-first point 1). It only shows while a HUD message is up and the menu is open during a game. Not filed yet.
- **The "single deferred call" is checked by its effect** (no focus at once, focus by the next frame, one `focus_entered`). GUT can't tell one deferral from three nested ones, because Godot flushes nested deferred calls in the same pass.
- **Line count:** `key_mapping.gd` went from 349 to 386 lines (131 removed, 168 added). The hook overrides, the restore-time opener check and their doc comments make up most of the added lines.
- **Next in #621:** focus name and path checks move to the menu stack in #1100 (Milestone 40).

---

## Reviewer's Guide

### File-Level Changes

| Change          | Details | Files |
|-----------------|---------|-------|
| Key Mapping.    | <ul><li>Extends `SettingsMenuBase`; base Back / teardown; focus, overlay and restore hooks; tracked connections.</li><li>Opener read on restore; single deferred Start focus; Back frees the `CanvasLayer` root.</li></ul> | `scripts/ui/menus/key_mapping.gd` |
| Scene.          | <ul><li>Script moved from the `CanvasLayer` root to a full-screen `KeyMapping` `Control` child; nodes and connections re-parented.</li></ul> | `scenes/key_mapping_menu.tscn` |
| Options menu.   | <ul><li>`_open_sub_menu()` ignores a request while a sub-menu is open (review fix).</li></ul> | `scripts/ui/menus/options_menu.gd` |
| Base menu.      | <ul><li>New `_get_node_to_free()` hook used by `_go_back()`; header lists all four menus.</li><li>Teardown returns focus to the restored menu on an unexpected exit (review fix).</li></ul> | `scripts/ui/menus/settings_menu_base.gd` |
| Other menus.    | <ul><li>`_on_previous_menu_restored()` doc comments: both exit paths, not "Back path only" (no code change).</li></ul> | `scripts/ui/menus/audio_settings.gd`, `scripts/ui/menus/gameplay_settings.gd`, `scripts/ui/menus/advanced_settings.gd` |
| GUT tests.      | <ul><li>New KMB suite (15: KMB-13 and the KMB-04 / 05 focus asserts from review; KMB-14 / 15 from CodeRabbit).</li><li>SMB-17, SMB-18; SMB-07 rewritten (review).</li><li>`GutTestHelper.key_mapping_menu_of()`; 11 suites rewritten for the root change, no case removed.</li></ul> | `test/gut/test_key_mapping_settings_base.gd`, `test/gut/test_settings_menu_base.gd`, `test/gut/gut_test_helper.gd`, and the suites listed in Key Change 6 |
| Milestone note. | <ul><li>This note.</li></ul> | `files/docs/milestones/27/Part_33_Key_Mapping_on_SettingsMenuBase.md` |

### Assessment against linked issues

| Issue                                                   | Objective                                                                 | Addressed | Explanation                                                        |
|---------------------------------------------------------|---------------------------------------------------------------------------|-----------|--------------------------------------------------------------------|
| <https://github.com/ikostan/SkyLockAssault/issues/1181> | The confirm-first results are recorded on the PR                          | ✅        | Confirm-first results, in this note and in the PR description.     |
| <https://github.com/ikostan/SkyLockAssault/issues/1181> | `key_mapping.gd` uses `SettingsMenuBase`, no duplicated exit or overlay code | ✅     | Key Changes 2-5.                                                   |
| <https://github.com/ikostan/SkyLockAssault/issues/1181> | Both opening paths return to the right menu and overlay                   | ✅        | KMB-02 to 05, 08, 09; Playwright BACK-06.                          |
| <https://github.com/ikostan/SkyLockAssault/issues/1181> | Remapping behaves as before                                               | ⏳        | All remap, conflict, Reset and toggle suites pass; manual itch.io check still to do. |
| <https://github.com/ikostan/SkyLockAssault/issues/1181> | All GUT, gdUnit4, Playwright and lint jobs pass, with no test cases removed | ⏳      | All pass locally. CI's Pull Request Pipeline passed on `8cfdab6`; the runs on later commits were cancelled or still running when this note was written. |
| <https://github.com/ikostan/SkyLockAssault/issues/1181> | The PR's milestone note is added under `files/docs/milestones/`           | ✅        | This note.                                                         |

---

## Contributors

### Human contribution (@ikostan)

- Filed #1181 from the #621 (Region 6) review, with the confirm-first steps, the implementation plan and the test list.
- Picked #1181 as the next task and created the `move-key-mapping-onto-settingsmenubase` branch.
- Opened #1345, pushed the refactor (`8cfdab6`) and both review fixes (`e01638a`, `c0513951`), and filled in the PR description.

### Bots / AI contributions

- **@claude (Opus 5.5)**
  - **Confirm-first**
    - Wrote a render probe and took screenshots of Audio and Key Mapping over a paused game with a HUD message, which showed Audio draws under the HUD. That decided the `CanvasLayer` root with the script on a `Control` child.
    - Traced every way to open Key Mapping (two openers) and checked the dialog path's overlays on `main` (no bug since #1165).
  - **Verification**
    - Ran the full GUT and gdUnit4 suites, `gdlint` and `gdformat`, the desktop benchmark, and Playwright `back_flow_test.py` / `no_error_logs_test.py` on a local `Web_thread_off` build.
    - Broke the code 10 ways to confirm the new tests fail (Verification).
  - **Review fixes**
    - Reproduced Sourcery's duplicate-open finding with KMB-13, then fixed it in Options' `_open_sub_menu()` for all four sub-menus. Re-ran GUT, gdUnit4 and every Playwright suite that calls an Options opener on a new web build.
    - Reproduced Sourcery's focus finding (KMB-04 / 05, SMB-07 failing), then fixed it in the base's teardown for all four menus, with the in-tree guard (SMB-18). Re-ran GUT, gdUnit4 and the same Playwright suites on another web build.
    - Fixed the four `_on_previous_menu_restored()` doc comments that still said "Back path only" (`301925b6`).
    - Reviewed CodeRabbit's KMB-14 / 15: ran them, and broke the code they cover 4 ways to confirm they fail.
    - Checked Sourcery's #621 rows against #621's own checkpoint answers, and drafted the PR description.
- **@sourcery-ai**
  - Found the duplicate-open stack corruption and the lost focus after an unexpected exit (both Medium, both fixed).
  - Posted the linked-issue checks: 8 of 10 #1181 requirements met at `8cfdab6`; for #621, 5 of 6 at `e01638a` and 4 of 6 at `3e54b2e`.
- **@coderabbitai**
  - Generated KMB-14 / 15 (`66026cd`): overlays after an unexpected web exit for both openers, and the other three Options JS openers blocked while Key Mapping is open.
