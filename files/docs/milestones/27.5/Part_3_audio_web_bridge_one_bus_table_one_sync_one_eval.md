<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# Clean up audio_web_bridge.gd: one bus table, one sync, one eval

---

## PR Summary

**Title:** Centralize web audio bridge callbacks  
**PR:** [#1354](https://github.com/ikostan/SkyLockAssault/pull/1354)  
**Branch:** `clean-up-audio_web_bridgegd-one-bus-table-for-dom-ids-and-callbacks-one-sync-one-eval` → `main`  
**Author:** @ikostan  
**Resolves:**

- [#1187 – [TASK] Clean up audio_web_bridge.gd: one bus table for DOM IDs and callbacks, one sync, one eval](https://github.com/ikostan/SkyLockAssault/issues/1187)

**Milestone:** Milestone 27.5: Separate test-only web code from production builds  
**Labels:** `web`, `menu`, `refactoring`

### Purpose

Sub-task 3 of #1184, the third step of Milestone 27.5. It covers four items in #618: the duplicate sync, the callback table, the batched `eval()` and the DOM IDs.

`audio_web_bridge.gd` wrote the same per-bus information in several places, so adding or renaming a bus meant editing all of them, and they could drift apart:

| Finding                 | Where on `main` (`c2e3c99`)                                                     | Before                                                                                                     |
|-------------------------|---------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------|
| Duplicate sync          | `sync_all_to_dom()` (`:144`), `_sync_all_dom_values()` (`:168`)                 | One hard-coded six buses and read `AudioManager` fields; the other looped `BUS_CONFIG` with `get_bus_state()` |
| Callbacks               | fields `:19-32`, wrappers `:249-345`, registration `:374-400`                   | 14 callback fields, 12 one-line bus wrappers (6 volume, 6 mute), a 14-line registration block                |
| Separate `eval()` calls | `toggle_dom_visibility()` (`:72`)                                               | One `eval()` per element: 14 calls each time the Audio menu opened or closed                                |
| DOM IDs in three places | overlay list (`:77-92`), `_get_slider_id_for_bus()` (`:444`), `_get_mute_id_for_bus()` (`:460`) | The same six buses' IDs written three times                                                                 |

Now one table holds each bus's DOM IDs and `window.*` names, one loop registers the callbacks, one function syncs the DOM, and opening or closing the Audio menu makes one `eval()`. The bridge went from 482 to 372 lines. Players and Playwright see the same `window.*` names, DOM IDs and values.

---

## Confirm-first results

Both points from #1187 were checked before and during the change.

- **1. #1154, #1165, #1180 and #1185 are merged: confirmed.** Most line numbers in #1187 had moved, since the file was 482 lines, not 526. The current ones are in the table above. The two sync functions (`:144`, `:168`), the fields (`:19-32`) and `toggle_dom_visibility()` (`:72`) matched. The wrappers were at `:249-345` (issue: `:289-384`), the registration at `:374-400` (`:407-439`), the ID lookups at `:444` / `:460` (`:488` / `:504`), and the caller at `audio_settings.gd:420-421` (`:485-487`).
- **2. A callback made with `.bind(bus)` receives `(args, bus)` in the web build: confirmed.** In GUT, AWB-23/24 call the callbacks the bridge stored on `window` with the browser's argument shape (`[[value]]`), and each reaches its own bus. In the real web build, the CI Playwright shard "Core Web Flows" passed 73/73 on `aa9a967`, including `volume_sliders_mutes_test.py`, `audio_flow_test.py`, `back_flow_test.py`, `reset_audio_flow_test.py`, `unmute_from_zero_test.py` and `navigation_to_audio_test.py`.
- **Baseline on `main` (`c2e3c99`):** the nine bridge-related GUT suites, 163/163.

---

## Key Changes

### 1. Audio web bridge (`scripts/system/audio_web_bridge.gd`)

- **`BUS_DOM`:** one const keyed by bus, with `slider`, `mute`, `volume_cb` and `mute_cb` for each of the six buses. The two button IDs (`BACK_BUTTON_ID`, `RESET_BUTTON_ID`) and callback names (`BACK_CALLBACK_NAME`, `RESET_CALLBACK_NAME`) sit next to it.
- **Registration from the table:** `_register_all_callbacks()` registers the two button callbacks, then loops `BUS_DOM` and registers `_on_change_volume_js.bind(bus)` and `_on_toggle_mute_js.bind(bus)` under each bus's `window.*` names.
- **One Dictionary instead of 14 fields:** `_js_callbacks: Dictionary[String, Variant]`, keyed by `window.*` name. `_register_js_callback(callable, window_property)` stores every reference there, so the JS callbacks aren't garbage-collected.
- **The 12 one-line bus wrappers are gone** (`_on_change_master_volume_js()` and the others).
- **One `eval()`:** `toggle_dom_visibility()` builds the 14 IDs from the table (`_get_overlay_ids()`) and makes one call with `SettingsMenuBase._build_overlay_js()`, as `update_web_overlays()` does.
- **One sync:** `sync_all_to_dom()` keeps its name and `js_window` guard and loops `AudioConstants.BUS_CONFIG` with `AudioManager.get_bus_state()`. `_sync_all_dom_values()` is removed; `toggle_dom_visibility()` calls `sync_all_to_dom()`. `audio_settings.gd` is unchanged.
- **ID lookups:** `_get_slider_id_for_bus()` and `_get_mute_id_for_bus()` read `BUS_DOM`.

### 2. Overlay helper (`scripts/ui/menus/settings_menu_base.gd`)

- **`_build_overlay_js()` checks that each element exists before changing it.** Each line is now `if (document.getElementById('x')) document.getElementById('x').style.display = '...';`. A missing ID skips only its own line instead of throwing and leaving every later element in the batch unchanged (Review, Sourcery finding 1).
- The helper is shared, so the Gameplay, Advanced, Key Mapping and Options overlays get the same protection.

### 3. Tests

**No test case was removed.**

- **`test/gut/test_audio_web_bridge.gd`: 32 tests (20 kept, 12 new).**
  - Rewritten, not dropped: AWB-02/03 check `_js_callbacks` instead of the removed field; AWB-04/05 expect one overlay `eval()` (13 calls in total on show, was 26); AWB-09/10/11 call `_on_change_volume_js(args, bus)` / `_on_toggle_mute_js(args, bus)` instead of the removed wrappers.
  - New: AWB-21 (the table has an entry for every bus in `BUS_CONFIG`, matching the page's IDs and names), AWB-22 (all 14 `window.*` names set and kept), AWB-23/24 (each bus's stored callback reaches only its own bus), AWB-25 (button callbacks emit their signals), AWB-26/27 (`sync_all_to_dom()` pushes every bus, and does nothing without a window).
  - New from CodeRabbit (`9954c5a`): AWB-28 (opening the overlay shows state set before the bridge started), AWB-29 (no window: show and hide are no-ops), AWB-30 (invalid payloads change nothing and write nothing to the page), AWB-31 (the volume callback clamps to 0–1).
  - New: AWB-32 (saves go to the suite's test file, Key Change 4).
- **`test/gut/test_toggle_mute_pipeline.gd`:** 3 calls to `_on_toggle_mute_music_js()` now call `_on_toggle_mute_js(args, BUS)`. Assertions unchanged.
- **`test/gut/test_unmute_from_zero.gd`:** 5 calls to the music, rotors and master wrappers now call `_on_toggle_mute_js(args, bus)`. Assertions unchanged.
- **`test/gut/test_settings_menu_base.gd`:** SMB-11 and SMB-15 expect the new line format. CodeRabbit tightened SMB-06 to check one batch, the global context and the exact new lines.

### 4. Bridge tests no longer write the real settings file

The volume and mute callbacks call `AudioManager.save_volumes()`, and `test_audio_web_bridge.gd` never redirected it, so a local GUT run wrote all 12 audio keys into `user://settings.cfg`. `before_each()` now points `AudioManager.current_config_path` at `user://test_audio_web_bridge.cfg`; `after_each()` deletes it and restores the real path and the last-audible volumes. CI was never affected, since every run starts clean.

---

## Design Decisions

- **`sync_all_to_dom()` keeps its public name** instead of the rename #618 suggested. `audio_settings.gd` calls it through `has_method("sync_all_to_dom")`, so a rename would fail silently if the string fell out of step, and it would edit `audio_settings.gd`, which #1180 had just rewritten.
- **`BUS_DOM` lives in the bridge, not in `AudioConstants`.** The IDs and `window.*` names only matter to the HTML overlay, and sub-task 6a (#1190) guards the bridge behind the test build, so the table goes with it.
- **The existence check is in the shared helper, not the bridge.** One change covers all five overlays. The original statement is still in each line word for word, so the many tests that look for `getElementById('x').style.display = '...'` pass unchanged; only the two exact-output tests changed.
- **The template string is split in two.** On one line it's over gdlint's 100 columns, and gdformat undoes a single wrapped literal. Two concatenated literals satisfy both.
- **The overlay `eval()` runs with `global_exec = true`,** matching `update_web_overlays()` and `restore_options_menu_dom()`. For `document.getElementById()` this behaves the same as before.
- **No page-side drift check in GUT** (Review, Sourcery finding 2). Playwright already fails on a page-only rename, and a GUT test reading `custom_shell.html` would break when #1189 moves the controls into `test_shell.html` and #1193 removes them from `custom_shell.html`. A static check of `BUS_DOM` against the test page fits the drift check planned in #1193.
- **The test isolation redirects the path only, without swapping the encryption key.** The other suites that isolate config also swap the key, but here the suite's log-level setting writes `settings.cfg` too, and with the test key Godot can't decrypt that file (engine error, 3 failing tests). A separate test file doesn't need a special key.

**Behavior changes to expect:**

- None for players or Playwright: same `window.*` names, DOM IDs and values.
- Opening or closing the Audio menu makes 1 `eval()` instead of 14.
- On every settings overlay, an element missing from the page is skipped instead of stopping the rest of the batch.

---

## Verification

Run locally with Godot 4.7.1-stable and GUT 9.7.1, set up as `gut_tests.yml` does; `gdlint` and `gdformat --check` (gdtoolkit 4.5.0) as in CI. Each PR commit below is byte-for-byte the code tested locally.

| State                                                                 | Result                                                                                                     |
|-----------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------|
| `main` (`c2e3c99`), nine bridge-related GUT suites                    | 163/163                                                                                                    |
| `4dbac15` (refactor), full GUT suite                                  | 1,466/1,466 (129 scripts, 17,382 asserts)                                                                  |
| `aa9a967` (overlay guard), full GUT suite                             | 1,466/1,466                                                                                                |
| `9954c5a` (CodeRabbit tests), bridge + settings-base suites           | 49/49                                                                                                      |
| `93eb897` (PR head), full GUT suite                                   | 1,471/1,471: 1,459 + 12 new                                                                                |
| `93eb897`, conflict markers in `test/` and `scripts/`                 | None                                                                                                       |
| `gdlint` / `gdformat --check` (`./scripts`)                           | Pass                                                                                                       |
| CI on `aa9a967`                                                       | GUT, gdUnit4, gdlint, Playwright (Core Web Flows 73/73, CI & Security), Benchmark Web and Desktop: all pass. The run shows cancelled because the next push superseded it |
| CI on `9954c5a`                                                       | Core Web Flows failed: its first test, `audio_flow_test.py`, hit the 30 s timeout and the Playwright driver crashed (`EPIPE`). This commit changed only GUT test files, so the game code was the same as `aa9a967`, where the shard passed |
| CI on `7931114`                                                       | Superseded: this commit had leftover conflict markers in `test_audio_web_bridge.gd`                         |
| CI on `93eb897`                                                       | Pull Request Pipeline **pending** when this note was written; Sourcery, Aikido and Release Drafter green    |

**Overlay guard in a real JS engine (Node):** the script Godot generates for the 14 audio IDs, run against a page missing `music-slider`. Old format: throws at `music-slider`, and only 3 of the 13 present elements are shown. New format: no error, all 13 shown.

**Real settings file:** with `user://settings.cfg` deleted, a run of `test_audio_web_bridge.gd` on `9954c5a` wrote all 12 audio keys into it. On `93eb897`, the same run writes no audio keys, and the suite's test file is deleted afterwards.

**Breaking the code on purpose** (local copy, undone after each run) shows the tests catch it:

| Change                                                    | Fails                               |
|-----------------------------------------------------------|-------------------------------------|
| One `volume_cb` name in `BUS_DOM` changed                 | 3 tests                             |
| Every volume callback bound to Master                     | AWB-23                              |
| The bridge stops clamping volume to 0–1                   | AWB-31                              |
| Invalid volume treated as 0.0 instead of rejected         | AWB-08, AWB-30                      |
| `sync_all_to_dom()` stops pushing mute states             | AWB-05, AWB-26, AWB-28              |
| `toggle_dom_visibility()` drops its `js_window` guard     | AWB-29                              |
| `_build_overlay_js()` drops the existence check           | SMB-06, SMB-11, SMB-15              |
| The suite stops redirecting saves to its test file        | AWB-32                              |

---

## Review

| Reviewer   | Finding                                                                                                                                       | Outcome                                                                                                                                                                                                          |
|------------|-----------------------------------------------------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Sourcery   | Medium: later overlays stay stale. With one combined script, a missing ID throws and leaves every later element unchanged                     | Valid; this PR caused it (the 14 separate calls were tolerant). Fixed in `aa9a967` in the shared helper, checked in Node. Thread resolved.                                                                        |
| Sourcery   | Medium: page callback drift goes undetected. The test compares `BUS_DOM` with literals instead of reading `custom_shell.html`                 | Not changed: Playwright fails on a page-only rename, and the HTML moves in #1189/#1193 (Design Decisions). Suggested for #1193's drift check. Thread resolved.                                                    |
| Sourcery   | Medium (at `7931114`): unresolved conflict markers in `test_audio_web_bridge.gd`                                                               | Valid. Fixed in `93eb897`. **Thread still open.**                                                                                                                                                                |
| Sourcery   | Linked-issue check at `7931114`: 4 of 9 #1187 requirements met, 2 partly (the conflict markers), 3 to check by hand                            | #5 and #6: the markers are gone in `93eb897`; GUT 1,471/1,471 locally. #7 (bound-callback order, Playwright): confirmed on `aa9a967`, 73/73. #8 (benchmark): jobs passed on `aa9a967`. #9 (prerequisites merged): confirmed. |
| CodeRabbit | Generated unit tests (`9954c5a`): AWB-28 to 31 and a stricter SMB-06                                                                           | All kept: each one fails on the bug it targets (Verification). AWB-29 and AWB-31 catch bugs no other test catches.                                                                                               |
| CodeRabbit | Pre-merge check: Description check failed (template sections not filled in)                                                                     | To fill in from this note.                                                                                                                                                                                       |
| DeepSource | Static analysis of `c2e3c99...7931114`                                                                                                         | No issues; grade A.                                                                                                                                                                                              |
| Aikido     | Security check                                                                                                                                 | Passed; Deep Review skipped.                                                                                                                                                                                     |
| Qodo       | Reviews paused for this account                                                                                                                | No review.                                                                                                                                                                                                       |

---

## Known Limitations / Follow-ups

- **CI was still pending** on `93eb897` when this note was written. The game code is the same as `aa9a967`, where every job passed, but GUT, gdUnit4, Playwright and the benchmark table still need checking on the head. If `audio_flow_test.py` times out again, it's worth a closer look rather than a rerun.
- **`7931114` has leftover conflict markers** (removed in `93eb897`). A squash merge keeps them out of `main`'s history.
- **Resolve the third Sourcery thread** (conflict markers) now that `93eb897` fixed it.
- **The audio callbacks and the bridge still ship in the production build.** Guarding the one registration loop behind the test build is sub-task 6a (#1190).
- **Page-side checks for #1193:** check `BUS_DOM`'s IDs and `window.*` names against `test_shell.html` without a browser. Playwright also never clicks `#audio-reset-button`; it calls `window.audioResetPressed([])` directly, so that button's `onclick` isn't exercised.
- **18 GUT suites set `Globals.settings.current_log_level`,** which is saved to the `[settings]` section of the real `user://settings.cfg`. After a local GUT run, the saved log level is DEBUG. Audio values aren't affected. Not filed yet.
- **Out of scope (#1187):** the parent-mute guards (#1154), `restore_options_menu_dom()` (#1165, #1180), the argument validators (#1185), guarding the registration behind the test build (#1190).
- **Next in #1184:** #1188 (typed fuel signal) is the last cleanup task. #1189 (test page and `Web_test` preset) waits for #1185 to #1188, and #1190 waits for this PR and #1189.

---

## Reviewer's Guide

### File-Level Changes

| Change             | Details                                                                                                                                                                                                  | Files                                                                          |
|--------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------|
| Audio web bridge.  | <ul><li>`BUS_DOM` table, button constants, `_js_callbacks` Dictionary.</li><li>Registration loop with `.bind(bus)`; 12 wrappers removed.</li><li>One overlay `eval()`; one table-driven `sync_all_to_dom()`.</li></ul> | `scripts/system/audio_web_bridge.gd`                                           |
| Overlay helper.    | <ul><li>`_build_overlay_js()` checks each element exists before changing it.</li></ul>                                                                                                                  | `scripts/ui/menus/settings_menu_base.gd`                                       |
| Bridge tests.      | <ul><li>20 cases kept (7 rewritten), 12 new (4 from CodeRabbit).</li><li>Saves redirected to a test file; AWB-32 guards it.</li></ul>                                                                  | `test/gut/test_audio_web_bridge.gd`                                            |
| Settings-base tests. | <ul><li>SMB-11/15 expect the new format; SMB-06 stricter (CodeRabbit).</li></ul>                                                                                                                     | `test/gut/test_settings_menu_base.gd`                                          |
| Mute tests.        | <ul><li>Calls to removed wrappers swapped for `_on_toggle_mute_js(args, bus)` (mechanical).</li></ul>                                                                                                  | `test/gut/test_toggle_mute_pipeline.gd`, `test/gut/test_unmute_from_zero.gd`    |

**Where to start:** `BUS_DOM` and `_register_all_callbacks()` at the top and bottom of `audio_web_bridge.gd`, then `_build_overlay_js()` in `settings_menu_base.gd` (the one change that affects other menus). In the tests, `_create_callable_bridge()` and the `CallableJSBridgeWrapper` double carry the new routing tests (AWB-22 to 25). The two mute suites are one-line swaps.

### Assessment against linked issues

| Issue                                                   | Objective                                                                       | Addressed | Explanation                                                                                                    |
|---------------------------------------------------------|---------------------------------------------------------------------------------|-----------|----------------------------------------------------------------------------------------------------------------|
| <https://github.com/ikostan/SkyLockAssault/issues/1187> | Each bus's DOM IDs and `window.*` names are defined once                         | ✅         | Key Change 1: `BUS_DOM`; AWB-21.                                                                               |
| <https://github.com/ikostan/SkyLockAssault/issues/1187> | No one-line bus wrappers; one Dictionary instead of 14 callback fields           | ✅         | Key Change 1: registration loop, `_js_callbacks`; AWB-22 to 24.                                                |
| <https://github.com/ikostan/SkyLockAssault/issues/1187> | `toggle_dom_visibility()` makes one `eval()`                                     | ✅         | Key Change 1; AWB-04/05.                                                                                       |
| <https://github.com/ikostan/SkyLockAssault/issues/1187> | One table-driven sync function, `sync_all_to_dom()`; `audio_settings.gd` unchanged | ✅         | Key Change 1; AWB-26 to 28. `audio_settings.gd` isn't in the diff.                                             |
| <https://github.com/ikostan/SkyLockAssault/issues/1187> | All GUT, gdUnit4 and Playwright suites pass, with no test cases dropped          | ⏳         | No test removed. GUT 1,471/1,471 locally on `93eb897`. On `aa9a967` (same game code) GUT, gdUnit4 and Playwright 73/73 passed in CI; head pipeline pending. |
| <https://github.com/ikostan/SkyLockAssault/issues/1187> | No benchmark regression; gdlint passes                                           | ⏳         | gdlint passes. Benchmark jobs passed on `aa9a967`; head table pending.                                         |

---

## Contributors

### Human contribution (@ikostan)

- Filed #1187 from the #618 findings, with the findings table, the confirm-first steps, the implementation plan and the test list, as sub-task 3 of #1184.
- Picked #1187 as the next task in Milestone 27.5 and opened #1354.
- Applied the refactor (`4dbac15`) and the overlay guard (`aa9a967`), and replied to both Sourcery threads.
- Requested CodeRabbit's unit-test generation (`9954c5a`).
- Added the settings-file isolation (`7931114`), resolved the merge conflict with CodeRabbit's commit and removed the leftover markers (`93eb897`).

### Bots / AI contributions

- **@claude (Opus 5.5)**
  - **Planning**
    - Recommended #1187 as the next PR (both #1187 and #1188 unblocked; #1187 larger and also needed by #1190), after checking every prerequisite was closed.
  - **Confirm-first**
    - Confirmed #1154, #1165, #1180 and #1185 were closed and found the moved line numbers.
    - Confirmed the bound-callback argument order with AWB-23/24, and then from the Playwright results on `aa9a967`.
  - **Verification**
    - Set up Godot 4.7.1 and GUT 9.7.1 the way CI does; ran the full suite on each step and checked each PR commit against the tested code.
    - Broke the code 8 ways to confirm the tests fail (Verification).
  - **Review**
    - Reproduced Sourcery finding 1 in Node, fixed it in the shared helper and drafted the thread reply.
    - Assessed Sourcery finding 2 (covered by Playwright, belongs in #1193) and drafted the reply.
    - Reviewed CodeRabbit's generated tests (ran them, confirmed each catches its bug).
    - Found and fixed the bridge suite writing the real `settings.cfg`, and added AWB-32.
    - Traced the `9954c5a` Playwright timeout to an unchanged-code run and checked the shard's history.
    - Drafted this note.
- **@coderabbitai**
  - Generated AWB-28 to 31 and a stricter SMB-06 (`9954c5a`).
  - Release-notes summary; flagged the unfilled PR description (pre-merge check).
- **@sourcery-ai**
  - Raised three Medium findings (stale overlays, page drift, conflict markers): two fixed, one answered.
  - Posted the reviewer's guide and the linked-issue check (4 of 9 at `7931114`, 3 to check by hand).
- **@deepsource-io**
  - Static analysis of `c2e3c99...7931114`: no issues, grade A.
- **@github-actions**
  - Release Drafter updated the draft release notes on each push.
