<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# Main menu, pause menu, Globals and fuel telemetry: test-only JS only in test builds (ci)

## PR Summary

**Title:** Main menu pause menu globals and fuel telemetry test only js only in test builds ci  
**PR:** [#1377](https://github.com/ikostan/SkyLockAssault/pull/1377) (open, head `e42afc68`)  
**Branch:** `main-menu-pause-menu-globals-and-fuel-telemetry-test-only-js-only-in-test-builds-ci` → `main`  
**Author:** @ikostan  
**Resolves:**

- [#1192 – [TASK] Main menu, pause menu, Globals and fuel telemetry: test-only JS only in test builds (ci)](https://github.com/ikostan/SkyLockAssault/issues/1192)

**Milestone:** Milestone 27.5: Separate test-only web code from production builds  
**Labels:** `web`, `testing`, `refactoring`

### Purpose

Sub-task 6c of #1184, the last of the GDScript sub-tasks. The main menu, the pause menu, `Globals` and the fuel telemetry adapter put Playwright-only callbacks and values on `window` (`startPressed`, `togglePause`, `godotInitialized`, `currentLogLevel`, `currentFuel` …). They checked only for `web`, so they also ran in the player build (`Web`, itch.io) and in `Web_benchmark`, including an `eval()` on every fuel change.

This PR makes them run only when both `web` and `ci` are present, the same gate #1190 and #1191 use. What players use stays on plain `web`: the menu music on the first input, the itch.io quit redirect and the settings encryption key.

| Preset | Feature tags | Before | After |
|---|---|---|---|
| `Web` (players) | none | 7 menu callbacks, `godotInitialized`/`currentLogLevel` from GDScript, `currentFuel` `eval()` on every fuel change | none of these |
| `Web_benchmark` | `benchmark` | same as `Web` | none of these |
| `Web_test` | `ci` | all of them | no change |
| `Web_thread_off` | `ci` | all of them | no change |
| Desktop | none | no web paths | no change |

Callbacks per script: main menu 3 (`startPressed`, `optionsPressed`, `quitPressed`), pause menu 4 (`togglePause`, `mainMenuPressed`, `resumePressed`, `pauseOptionsPressed`).

---

## Confirm-first results

- **#1166, #1169, #1186, #1188 and #1189 are merged.** The four scripts already used `os_wrapper` and `js_bridge_wrapper` (#1186), and the adapter already checked web in `setup()` (#1188).
- **Every site in #1192's table was re-checked against `main`.** All four test-only sites were still there, and the three player-facing sites (music start, quit redirect, encryption key) were left alone.
- **One site the issue didn't list.** With the main menu callbacks gone, the player page's hidden START, OPTIONS and QUIT buttons threw a `TypeError` on Enter, since they can still be focused with Tab. Sourcery found it, and the shell handlers are now guarded (Key Changes 3).

---

## Key Changes

### 1. The gate (four scripts)

Each script gets its own `_is_test_build()`: `os_wrapper.has_feature("web") and os_wrapper.has_feature("ci")`.

- **`scripts/ui/menus/main_menu.gd`:** registration in `_ready()` (step 3) and `_unset_main_menu_window_callbacks()` use it. The first-input music start and the itch.io quit redirect stay on plain `web`.
- **`scripts/ui/menus/pause_menu.gd`:** the same for `togglePause`, `mainMenuPressed`, `resumePressed`, `pauseOptionsPressed` and `_unset_pause_menu_window_callbacks()`.
- **`scripts/core/globals.gd`:** `window.godotInitialized` and `window.currentLogLevel` at startup, and the log-level mirror in `_on_setting_changed()`, need `_is_test_build()`. The encryption key's `web_fallback` device ID is unchanged. The duplicate startup `currentLogLevel` `eval()` from the first push was removed (`6655baa5`).
- **`scripts/system/web_telemetry_adapter.gd`:** `_ready()` frees the adapter, and `setup()` does nothing, unless it's a test build.
- **`scripts/core/main_scene.gd`:** comments only. It still creates the adapter, which gates itself.

### 2. Docstrings (`f1976403`)

The docstring contract flagged 8 members in the touched files that had none: `LogLevel`, `MessageType`, `parallax_screens_tall`, `QUIT_DIALOG_DEFAULT_PATH`, `quit_dialog_path`, `intro_delay`, `fade_duration` and `audio_flush_delay`. All 8 now have docs.

### 3. Player shell (`custom_shell.html`, `9191317c`)

The START, OPTIONS and QUIT handlers are guarded (`window.startPressed && window.startPressed([])`), like the pause buttons already were. The buttons are invisible but can be focused with Tab, so without the guard, Enter threw a `TypeError` once the callbacks were gone.

### 4. Test doubles: rewritten, not dropped

- `test_web_telemetry_adapter.gd` and `test_main_scene_web_telemetry.gd`: the fake `OSWrapper` answers true for `"ci"` too, or the adapter would free itself.
- `test_menu_window_callbacks.gd`: new `_as_test_build()` helper. WCB-11, 13, 14 and 24 mark the menu as a test build before seeding `window`, or the clean-up would leave `window` alone.
- `test_web_wrapper_routing.gd`: doc comment only. Its double already answers every feature with the same value.

### 5. New tests

- **`test/gut/test_core_web_test_build_gate.gd`, CTG-01 to CTG-17.** `FeatureOS` reports exactly the tags it's given, one feature set per preset (test, player, benchmark, desktop, `ci`-only). `SpyBridge` records every `eval()`, `get_interface()` and `create_callback()`.
  - **The gate:** CTG-01 checks `_is_test_build()` in all four scripts for all five feature sets.
  - **Menus:** registration in a test build (CTG-02, 08), nothing outside one (CTG-03, 09), clean-up leaves `window` alone outside a test build (CTG-04, 10) and clears it in one (CTG-05, 11).
  - **Players keep:** the first-input music (CTG-06), the itch.io quit redirect (CTG-07) and the `web_fallback` encryption key (CTG-14).
  - **Globals:** startup and log-level `eval()` in a test build (CTG-12), none outside one (CTG-13).
  - **Adapter:** frees itself (CTG-15), `setup()` is a no-op before the free (CTG-16), publishes in a test build (CTG-17).
- **Added by CodeRabbit (`6a7923a9`):**
  - CTG-03, 09 and 13 now also run with the desktop and `ci`-only feature sets; CTG-04 and 10 also run with `ci`-only.
  - The adapter's "disconnects the previous resource" test now runs for web off with `ci` on, and for web on with `ci` off.
  - New Playwright test `test_player_shell_keyboard_activation_of_main_menu_overlays` in `tests/ci/test_web_test_shell.py`: Tab to START, OPTIONS and QUIT on the player page and press Enter, with the hooks absent, registered or cleared. It expects no page errors, and exactly one call per hook when registered.

### 6. Milestone note for #1375 (`afe518ca`)

The Part 8 note for the settings menus (#1191, PR #1375) was missed at that merge and was added here.

---

## Design Decisions

- **Per-script `_is_test_build()`**, like #1190 and #1191, not a shared helper. The four scripts share no base class, and each check reads its own `os_wrapper`, so tests can fake it.
- **Clean-up is gated too.** Outside a test build, a menu never touches `window`, even if one was injected.
- **The adapter gates itself.** `main_scene.gd` keeps creating it. The adapter frees itself in `_ready()`, and `setup()` also checks, because it can run in the same frame, before the free.
- **Shell guards only for START, OPTIONS and QUIT.** The other unguarded overlay controls start as `display: none`, and since #1191 the player build never shows them.
- **`ci` is the test-build marker**, as in #1190 and #1191: saved in `Web_test` and `Web_thread_off` (#1189) and injected by `inject_ci_flag.py`.
- **Out of scope (#1192):** the `window.godotInitialized` set by the page's own boot script (`custom_shell.html:305`), and removing the overlay HTML from the player page. Both belong to sub-task 7 (#1193).

**Behavior changes to expect:**

- `Web` (players) and `Web_benchmark`: no main or pause menu callbacks on `window`, no `window.godotInitialized` or `window.currentLogLevel` from GDScript, and no telemetry adapter. Menus, pause, music, quit and settings work as before.
- `Web_test`, `Web_thread_off` and desktop: no change.
- Anything other than Playwright that reads these `window` values must use `Web_test` or `Web_thread_off`. The benchmark harness doesn't read them.

---

## Verification

| State | Result |
|---|---|
| Local GUT, full suite, before `6a7923a9` (Godot 4.7.1, GUT 9.7.1, headless) | 1509/1509 (+17 CTG tests; nothing dropped) |
| Local GUT against the old code | The 8 gate checks fail and the 9 "unchanged behavior" checks pass, as intended |
| Local gdUnit4 (6.2.0, run like `gdunit4_tests.yml`) | 170/170 |
| CI at `f6cf2baf` (first push) | Failed: GUT (the duplicate startup `currentLogLevel` `eval()`) and the docstring contract (8 members without docs). Fixed in `6655baa5` and `f1976403`. |
| CI at `6655baa5`, `9191317c`, `555fba75`, `6a7923a9` | Cancelled when the next push arrived |
| CI at `e42afc68` (head) | All green: Browser Functional Tests (Build Web Artifact, Core Web Flows, CI & Security, Threaded Boot Check), Performance Benchmark (Desktop, Web), GUT, gdUnit4, CI/CD Infrastructure Tests, lint and format, docstring contract, Markdown lint |
| Local, `tests/ci/test_web_test_shell.py` at `6a7923a9` | 14/14, including the 3 new player-shell cases |

**Breaking the code on purpose** (local copy, undone after the run):

| Change | Fails |
|---|---|
| Remove the three `window.startPressed && …` guards from `custom_shell.html` | `test_player_shell_keyboard_activation_of_main_menu_overlays[absent]` and `[cleared]` (`registered` still passes) |

**Still to run by hand** (#1192 test matrix): the `Web_thread_off` local runs (headless, headed, `run_pipeline.sh`, docker-compose nginx); the local `Web` export check (menu music on first click, Start, fuel runs low, pause and resume, Options from pause, back to the main menu, log-level change, Quit → itch.io; Tab + Enter on the hidden START button does nothing; `window.startPressed`, `window.togglePause` and `window.currentFuel` are `undefined`; no console errors); the same check on itch.io after the deploy from `main`.

---

## Review

| Reviewer | Finding | Outcome |
|---|---|---|
| Sourcery | Critical (`globals.gd`): with `web` and `ci`, startup sent `window.currentLogLevel` twice, so CTG-12, WWR-12 and WWR-22 failed | Fixed in `6655baa5`: one gated startup block. Sourcery marked it addressed at `9191317c`, the head when it re-reviewed. |
| CodeRabbit | Major (`globals.gd`): the same duplicate startup `currentLogLevel` `eval()` | Fixed in `6655baa5`. Confirmed by CodeRabbit. |
| Sourcery | High (`main_menu.gd`): the player page's START, OPTIONS and QUIT handlers call the now-missing callbacks; keyboard activation throws and stops the key event | Fixed in `9191317c` (shell guards). Confirmed by Sourcery. Covered by CodeRabbit's Playwright test (`6a7923a9`). |
| Sourcery | Low (`globals.gd`): `_on_setting_changed()` docs still said the log level is mirrored on all web builds | Fixed in `6655baa5`. Confirmed by Sourcery. |
| Sourcery | Linked-issue check at `6a7923a9`: 5 of 7 met, 2 to check by hand | The 2 open ones are the by-hand matrix rows and the confirm-first process (see Confirm-first results). |
| CodeRabbit | Pre-merge check at `f6cf2baf`: the description was the empty template | The description was filled in afterwards. |
| CodeRabbit | Unit-test generation, on request | Committed as `6a7923a9` (Key Changes 5). Reviewed: kept; no coverage lost (see Known Limitations for 3 nits). |
| DeepSource | Static analysis of `3da98eb...e42afc6` | Grade A, no inline issues. Autofix formatted `test_web_test_shell.py` with Black and isort (`e42afc68`). |
| Qodo | Reviews paused for this account | No review. |

---

## Known Limitations / Follow-ups

- **By-hand rows of the #1192 matrix** are still open (see Verification).
- **The player page still holds the overlay HTML and its `onclick` handlers.** Only START, OPTIONS and QUIT are guarded; the others are never shown in the player build. #1193 removes them.
- **`window.godotInitialized` is still set by the page's own boot script** in every build (`custom_shell.html:305`). #1193.
- **Nits in CodeRabbit's tests (`6a7923a9`), not fixed:**
  - CTG-04 and CTG-10 run with `PLAYER_BUILD` and `CI_ONLY` only, while their siblings CTG-03, 09 and 13 run with all four non-test feature sets.
  - The adapter test's parameters are unnamed booleans (`params[0]`, `params[1]`).
  - The new Playwright test's IDs read `[absent-exported_shell0]`; `ids=["custom_shell"]` would make them readable.
- **The PR description cites `a1eaff8` for the docstrings;** the commit on the branch is `f1976403`.

---

## Reviewer's Guide

### File-Level Changes

| Change | Details | Files |
|---|---|---|
| Menu gate. | <ul><li>`_is_test_build()`: `web` and `ci`.</li><li>Registration and clean-up use it; music and quit redirect stay on `web`.</li></ul> | `scripts/ui/menus/main_menu.gd`, `scripts/ui/menus/pause_menu.gd` |
| Globals gate. | <ul><li>Startup `window.*` values and the log-level mirror use `_is_test_build()`.</li><li>One startup `currentLogLevel` `eval()`.</li></ul> | `scripts/core/globals.gd` |
| Adapter gate. | <ul><li>`_ready()` frees it and `setup()` is a no-op outside test builds.</li><li>`main_scene.gd`: comments only.</li></ul> | `scripts/system/web_telemetry_adapter.gd`, `scripts/core/main_scene.gd` |
| Player shell. | <ul><li>START, OPTIONS and QUIT handlers check their callback exists.</li></ul> | `custom_shell.html` |
| Test doubles. | <ul><li>Fake `OSWrapper`s report `ci`.</li><li>WCB-11/13/14/24 mark the menu as a test build.</li></ul> | `test/gut/test_web_telemetry_adapter.gd`, `test/gut/test_main_scene_web_telemetry.gd`, `test/gut/test_menu_window_callbacks.gd`, `test/gut/test_web_wrapper_routing.gd` |
| Gate tests. | <ul><li>CTG-01 to CTG-17.</li><li>Player-shell keyboard test.</li></ul> | `test/gut/test_core_web_test_build_gate.gd`, `tests/ci/test_web_test_shell.py` |
| Milestone note for #1375. | <ul><li>Part 8, added after that merge.</li></ul> | `files/docs/milestones/27.5/Part_8_Settings_menus_register_test_callbacks_&_test_buttons_only_in_test_builds_ci.md` |

**Where to start:** the four `_is_test_build()` call sites (`main_menu.gd` `_ready()` step 3 and `_unset_main_menu_window_callbacks()`, the same two in `pause_menu.gd`, `globals.gd` `_ready()` and `_on_setting_changed()`, `web_telemetry_adapter.gd` `_ready()` and `setup()`), then `test_core_web_test_build_gate.gd` from its header list. The shell lines, docstrings, `main_scene.gd` comments and test-double edits are mechanical.

### Assessment against linked issues

| Issue | Objective | Addressed | Explanation |
|---|---|---|---|
| <https://github.com/ikostan/SkyLockAssault/issues/1192> | Main and pause menu callbacks, the Globals test values and the telemetry adapter exist only when both `web` and `ci` are present | ✅ | Key Changes 1; CTG-01 to 05, 08 to 13, 15 to 17. |
| <https://github.com/ikostan/SkyLockAssault/issues/1192> | Music start, quit redirect and the encryption-key line unchanged | ✅ | CTG-06, 07, 14. |
| <https://github.com/ikostan/SkyLockAssault/issues/1192> | Every row in "Every preset, every flow" passes | ❌ | CI rows pass at the head. The `Web_thread_off` local runs, the `Web` export check and the itch.io check are still by hand. |
| <https://github.com/ikostan/SkyLockAssault/issues/1192> | All GUT, gdUnit4 and Playwright suites pass, with no test cases dropped | ✅ | No test dropped. GUT 1509/1509 and gdUnit4 170/170 locally; GUT, gdUnit4 and Playwright pass in CI at the head. |

---

## Contributors

### Human contribution (@ikostan)

- **Planning**
  - Designed the #1184 epic and split the test-only GDScript into 6a (#1190, audio bridge), 6b (#1191, settings menus) and 6c (#1192, this PR), ahead of the player-page strip (#1193).
  - Filed #1192 with the confirm-first steps, the per-script table, the list of player-facing lines to keep, the behavior table, the out-of-scope list and the test matrix.
  - Ordered the work so #1192 started only after #1166, #1169, #1186, #1188 and #1189 were merged, and after #1190 and #1191 had set the `ci` gate pattern.
- **Implementation**
  - Opened #1377 and committed the gate and the CTG suite (`f6cf2baf`), the duplicate-`eval()` and docs fix (`6655baa5`) and the docstrings (`f1976403`), and merged the branch updates (`555fba75`).
- **Review triage**
  - Triaged Sourcery's 3 findings and CodeRabbit's 1, and had each checked before fixing it.
  - Triggered CodeRabbit's unit-test generation and had its tests (`6a7923a9`) reviewed before keeping them.
- **Testing and CI**
  - Ran the full GUT (1509/1509) and gdUnit4 (170/170) suites locally.
  - Investigated the failed first push (GUT and the docstring contract) and pushed the fixes until CI was all green at the head.
- **Coordination**
  - Kept the PR to #1192, and kept the page's boot-script flag and the overlay HTML for #1193.
  - Spotted that #1375 had merged without its milestone note and added it to this PR (Part 8).
  - Controls every push and the merge.

### Bots / AI contributions

- **@claude (Opus 5.5)**
  - Guarded the player shell's START, OPTIONS and QUIT handlers (`9191317c`) and co-wrote the Part 8 note (`afe518ca`).
  - Reviewed CodeRabbit's tests: ran `test_web_test_shell.py` (14/14), removed the shell guards to show the new test catches it, and checked that no adapter coverage was lost. Wrote this note.
- **@sourcery-ai**
  - Reviewed the PR: 1 critical (duplicate startup `eval()`), 1 high (player shell `TypeError`) and 1 low (stale docs), all fixed and confirmed.
  - Posted the reviewer's guide and the linked-issue check (5 of 7 met at `6a7923a9`, 2 by hand).
- **@coderabbitai**
  - Reviewed the PR: 1 major (the same duplicate `eval()`), fixed and confirmed. Posted the walkthrough and flagged the empty description at `f6cf2baf`.
  - Generated unit tests on request (`6a7923a9`): wider CTG feature sets, the adapter's `ci`-off case and the player-shell keyboard test.
- **@deepsource-io**
  - Static analysis of `3da98eb...e42afc6`: grade A.
  - Autofix (`deepsource-autofix`) formatted `test_web_test_shell.py` with Black and isort (`e42afc68`).
- **@github-actions**
  - Release Drafter updated the draft release notes on each push.
