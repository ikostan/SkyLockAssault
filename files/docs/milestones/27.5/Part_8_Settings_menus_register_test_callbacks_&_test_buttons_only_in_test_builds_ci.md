<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# Settings menus: register test callbacks and test buttons only in test builds (ci)

## PR Summary

**Title:** Gate settings web controls to test builds  
**PR:** [#1375](https://github.com/ikostan/SkyLockAssault/pull/1375) (merged as `3da98eb`)  
**Branch:** `settings-menus-register-test-callbacks-and-test-buttons-only-in-test-builds-ci` → `main`  
**Author:** @ikostan  
**Resolves:**

- [#1191 – [TASK] Settings menus: register test callbacks and test buttons only in test builds (ci)](https://github.com/ikostan/SkyLockAssault/issues/1191)

**Milestone:** Milestone 27.5: Separate test-only web code from production builds  
**Labels:** `web`, `refactoring`

### Purpose

Sub-task 6b of #1184. The Options, Gameplay, Advanced and Key Mapping menus register `window.*` callbacks and show hidden DOM buttons with `eval()`. Both exist only so Playwright can drive the menus. They checked only for `web`, so they also ran in the player build (`Web`, itch.io) and in `Web_benchmark`.

This PR makes them run only when both `web` and `ci` are present, the same gate #1190 put on `AudioWebBridge`. The menus themselves work the same in every build: only the test hooks are gone from player and benchmark builds.

| Preset | Feature tags | Before | After |
|---|---|---|---|
| `Web` (players) | none | 13 `window.*` callbacks across the 4 menus, overlay `eval()` on open, Back and sub-menu changes, Advanced FPS/Reset DOM sync | no callbacks, no `eval()` |
| `Web_benchmark` | `benchmark` | same as `Web` | no callbacks, no `eval()` |
| `Web_test` | `ci` | callbacks and overlays | no change |
| `Web_thread_off` | `ci` | callbacks and overlays | no change |
| Desktop | none | no web paths | no change |

Callbacks per menu: Options 5, Gameplay 3, Advanced 4, Key Mapping 1. Audio's Options overlay swap goes through `SettingsMenuBase`, so it is gated too.

---

## Confirm-first results

- **#1166, #1180, #1181, #1182 and #1189 are merged: confirmed.**
- **Every web check in the five scripts was listed, and two more turned up.** Besides the sites in #1191's table, `advanced_settings.gd` sends a DOM-sync `eval()` from Reset and from the FPS toggle. Both are now gated.
- **The issue's assumption about test doubles was wrong for two files.** #1191 says the web fakes already answer true for every feature. `MockOSWrapper` in `test_advanced_settings_lifecycle.gd` and in `test_audio_settings_lifecycle.gd` answered true only for `"web"`, so those suites would have stopped testing the web paths. Both were rewritten (Key Changes 3).

---

## Key Changes

### 1. The shared gate (`scripts/ui/menus/settings_menu_base.gd`)

- New `_is_test_build()`: `_is_web()` (web feature and a JS bridge) plus `has_feature("ci")`.
- `update_web_overlays()` uses it, so the base sends no overlay `eval()` outside test builds. This covers every menu on the base, Audio included.
- Header, `update_web_overlays()` and `js_window` docs now say "test builds only" (`0177c834`).

### 2. The menus

- **`gameplay_settings.gd`:** registration in `_ready()` and `_unset_gameplay_settings_window_callbacks()` use `_is_test_build()`. The three callback refs are now `Variant`, not `JavaScriptObject`, like the other menus (`fb7389a9`); this is a type annotation only.
- **`advanced_settings.gd`:** the consolidated web guard in `_ready()`, `_unset_advanced_window_callbacks()`, and the Reset and FPS-toggle DOM sync use `_is_test_build()`.
- **`key_mapping.gd`:** registration in `_ready()` and `_unset_key_mapping_window_callbacks()` use `_is_test_build()`.
- **`options_menu.gd`:** Options doesn't extend `SettingsMenuBase`, so it gets its own `_is_test_build()` (`web` and `ci`). The show and register block in `_ready()`, `_hide_web_overlays()` and `_unset_options_menu_window_callbacks()` use it. Its comments were updated to say "test builds only" (`0177c834`).

### 3. Test doubles: rewritten, not dropped

- `test_advanced_settings_lifecycle.gd`, `MockOSWrapper`: answers true for `"web"` or `"ci"`.
- `test_audio_settings_lifecycle.gd`, `MockOSWrapper`: the same.
- `test_audio_settings_lifecycle.gd`, ASL-18: gets a direct "no `eval()` in the player build" check. Its loop over the eval calls now runs over an empty list (the Options overlay restore it used to see is gone), so without the new assert it would pass without checking anything.

### 4. New tests (`test/gut/test_settings_menus_test_build_gate.gd`, TBG-01 to TBG-15)

- `FeatureOSWrapper` reports exactly the tags it is given, so each test stands in for one preset. `SpyJSBridgeWrapper` records every `eval()`, `get_interface()` and `create_callback()`, and returns the handler `Callable` as the "JS callback".
- **Gates:** TBG-01 (`SettingsMenuBase._is_test_build()`: true only for `web`+`ci` with a bridge), TBG-02 (`OptionsMenu._is_test_build()`), TBG-03 (`update_web_overlays()` sends no `eval()` without `ci`, one with it).
- **Per menu**, for Options, Gameplay, Advanced and Key Mapping:
  - **Test build:** each `window.*` entry is the callback for that menu's own handler, and each overlay ID's own display assignment ends up `'block'` (TBG-04, 07, 10, 13).
  - **Player and benchmark builds:** no `eval()`, no window lookup, no callback and no `js_window` on open or on Back (TBG-05, 08, 11, 14). TBG-11 also checks that the FPS toggle and Reset still change the settings, with no DOM sync.
  - **Clean-up without `ci`:** leaves `window` untouched (TBG-06, 09, 12, 15).
- Advanced and Key Mapping keep their callback owner id in a static var; the suite resets both after each test so nothing leaks to other suites.

---

## Design Decisions

- **One check in the base, one in Options.** #1191 asked for a single place in `SettingsMenuBase`. Options doesn't extend the base, so it carries the same two-feature check itself instead of being moved onto the base in this PR.
- **`_is_web()` stays.** `_is_test_build()` builds on it; nothing else changes its meaning.
- **`ci` is the test-build marker**, as in #1190: saved in `Web_test` and `Web_thread_off` (#1189) and injected by `inject_ci_flag.py`.
- **Gameplay's callback refs became `Variant`.** `JavaScriptObject` is an abstract engine class, so off web nothing but null fits a ref typed that way, and a test couldn't check that a real callback was registered. Options, Advanced and Key Mapping already used `Variant` for this reason.
- **Overlay checks parse each assignment.** TBG matches every `display` assignment to its own element, including Advanced's `var fpsEl = document.getElementById('fps-toggle')` form, so another element's `'block'` in the same `eval()` can't count.
- **Out of scope (#1191):** the `globals.gd` test signals and `web_telemetry_adapter.gd` (#1192); removing the overlay HTML from the player page (#1193).

**Behavior changes to expect:**

- `Web` (players) and `Web_benchmark`: the settings menus register no `window.*` callbacks and send no overlay or DOM-sync `eval()`. Settings, Reset and Back work as before.
- `Web_test`, `Web_thread_off` and desktop: no change.

---

## Verification

| State | Result |
|---|---|
| Local GUT, full suite, `main` at `c193a73` (Godot 4.7.1, GUT 9.7.1, headless) | 1477/1477 |
| Local GUT, full suite, with `a5ddc3eb` | 1492/1492 (+TBG-01 to TBG-15; nothing dropped) |
| Local GUT, full suite, with `fb7389a9` | 1492/1492 |
| Local gdformat, gdlint (changed scripts) | Pass (`a5ddc3eb`, `fb7389a9`, `0177c834`) |
| CI at `a5ddc3eb`, `fb7389a9` and `0177c834` (head) | All green on each: Browser Functional Tests (Build Web Artifact, Core Web Flows, CI & Security, Threaded Boot Check), Performance Benchmark (Desktop, Web), GUT, gdUnit4, lint and format, docstring contract |

**Breaking the code on purpose** (local copy, undone after the run):

| Change | Fails |
|---|---|
| Options shows `gameplay-button` as `'none'` while the other buttons stay `'block'` in the same `eval()` | TBG-04 |
| Gameplay sets `window.changeDifficulty = null` | TBG-07 |

**Still to run by hand** (#1191 test matrix): the `Web_thread_off` local runs (headless, headed, `run_pipeline.sh`, docker-compose nginx); the local `Web` export check (every settings menu by mouse and keyboard, settings persist, `window.optionsBackPressed` and the other callbacks are `undefined`, no console errors); the same check on itch.io after the deploy from `main`.

---

## Review

| Reviewer | Finding | Outcome |
|---|---|---|
| Sourcery | Medium: the spy returned null callbacks, so TBG-04/07/10/13 passed with every `window.*` entry null | Fixed in `fb7389a9`: the spy returns the handler `Callable`, and each entry must equal that menu's handler. Gameplay's refs became `Variant` to allow it. Confirmed by Sourcery. |
| Sourcery | Medium: `_assert_shown` matched the ID and `'block'` anywhere in one `eval()`, so a hidden overlay could pass | Fixed in `fb7389a9`: each ID's own final display assignment must be `'block'`. Confirmed by Sourcery. |
| Sourcery | Low: Options comments still said "only on web" and "if on web" | Fixed in `0177c834`, plus the same two stale comments in `settings_menu_base.gd`. Confirmed by Sourcery. |
| Sourcery | Linked-issue check at `0177c834`: 3 of 8 met, 5 to check by hand | Requirement 8 (desktop GUT and gdUnit4 pass with no test dropped) is met by CI and the local run. The other 4 are the by-hand rows above. |
| CodeRabbit | Pre-merge check: Description check failed | Open: merged with the empty PR template. This note holds the content. |
| DeepSource | Static analysis of `c193a73...0177c83` | Grade A. |
| Qodo | Reviews paused for this account | No review. |

---

## Known Limitations / Follow-ups

- **By-hand rows of the #1191 matrix** are still open (see Verification).
- **The PR description is the empty template**, and this note was added after the merge.
- **The player page still holds the settings test controls and their `onclick` handlers.** They are never shown in the player build, so nothing calls the now-undefined callbacks. #1193 removes them.
- **#1191's text** lists neither Advanced's Reset and FPS-toggle DOM sync nor the two test doubles that needed `ci`.

---

## Reviewer's Guide

### File-Level Changes

| Change | Details | Files |
|---|---|---|
| Shared gate. | <ul><li>`_is_test_build()`: web, a JS bridge and `ci`.</li><li>`update_web_overlays()` uses it.</li></ul> | `scripts/ui/menus/settings_menu_base.gd` |
| Menus. | <ul><li>Registration, clean-up and DOM-sync `eval()` use `_is_test_build()`.</li><li>Options has its own `_is_test_build()`.</li><li>Gameplay's callback refs are `Variant`.</li></ul> | `scripts/ui/menus/options_menu.gd`, `scripts/ui/menus/gameplay_settings.gd`, `scripts/ui/menus/advanced_settings.gd`, `scripts/ui/menus/key_mapping.gd` |
| Test doubles. | <ul><li>Fake `OSWrapper`s report `web` and `ci`.</li><li>ASL-18 asserts no `eval()` at all.</li></ul> | `test/gut/test_advanced_settings_lifecycle.gd`, `test/gut/test_audio_settings_lifecycle.gd` |
| Gate tests. | <ul><li>TBG-01 to TBG-15: gates, test-build registration and overlays, player and benchmark builds, clean-up.</li></ul> | `test/gut/test_settings_menus_test_build_gate.gd` |

**Where to start:** `_is_test_build()` and `update_web_overlays()` in `settings_menu_base.gd`, then `_is_test_build()` in `options_menu.gd`, then TBG-04 and TBG-05. The per-menu edits are one condition each.

### Assessment against linked issues

| Issue | Objective | Addressed | Explanation |
|---|---|---|---|
| <https://github.com/ikostan/SkyLockAssault/issues/1191> | Settings menus register test callbacks and show test buttons only when both `web` and `ci` are present | ✅ | Key Changes 1–2; TBG-01 to TBG-04, 07, 10, 13. |
| <https://github.com/ikostan/SkyLockAssault/issues/1191> | Player and benchmark builds get no settings `window.*` callbacks and no test-button `eval()`; real settings still work | ✅ | TBG-05, 08, 11, 14. To confirm by hand on the `Web` export and on itch.io. |
| <https://github.com/ikostan/SkyLockAssault/issues/1191> | Every row in the test matrix passes | ❌ | CI rows pass at every commit. The `Web_thread_off` local runs, the `Web` export check and the itch.io check are still by hand. |
| <https://github.com/ikostan/SkyLockAssault/issues/1191> | All GUT, gdUnit4 and Playwright suites pass, with no test cases dropped | ✅ | No test dropped. GUT 1492/1492 locally; GUT, gdUnit4 and Playwright pass in CI. |

---

## Contributors

### Human contribution (@ikostan)

- **Planning**
  - Designed the #1184 epic and split the test-only GDScript into 6a (#1190, audio bridge), 6b (#1191, settings menus) and #1192 (main menu, pause menu, `Globals`, telemetry), ahead of the player-page strip (#1193).
  - Filed #1191 with the confirm-first steps, the per-file plan, the behavior table, the out-of-scope list and the test matrix.
  - Ordered the work so #1191 starts only after #1166, #1180–#1182 and #1189 were merged, and after #1190 had set the `ci` gate pattern.
- **Implementation**
  - Opened #1375 and applied and committed every change: the gate and tests (`a5ddc3eb`), the stronger gate tests (`fb7389a9`) and the comment fixes (`0177c834`).
- **Review**
  - Brought each Sourcery finding to the session as it appeared and had each one checked before fixing it.
  - Asked for full updated files, with exact paths, for every change.
- **Testing and CI**
  - Ran the PR through the full CI on each push: browser tests, both benchmarks, GUT, gdUnit4, lint and the docstring contract.
- **Coordination**
  - Kept the PR to #1191 only, controlled every push and the merge, and kept #1192 and #1193 for their own PRs.
  - Spotted the missing milestone note after the merge and asked for it.

### Bots / AI contributions

- **@claude (Opus 5.5)**
  - **Confirm-first:** checked the five prerequisites, listed every web check, and found the two extra Advanced `eval()` sites and the two test doubles that needed `ci`.
  - **Verification:** ran the full GUT suite on Godot 4.7.1 before and after each change, broke the code on purpose for both Sourcery fixes, ran gdformat and gdlint, and wrote this note.
- **@sourcery-ai**
  - Reviewed the PR: 2 medium findings (null callbacks, per-element overlay check) and 1 low (stale Options comments), all fixed and confirmed.
  - Posted the reviewer's guide, the summary and the linked-issue check (3 of 8 met at `0177c834`, 5 by hand).
- **@coderabbitai**
  - Reviewed the PR and posted the walkthrough and summary; flagged the unfilled PR description (pre-merge check).
- **@deepsource-io**
  - Static analysis of `c193a73...0177c83`: grade A.
- **@qodo-code-review**
  - Reviews paused for this account; no review.
- **@github-actions**
  - Release Drafter updated the draft release notes on each push.
