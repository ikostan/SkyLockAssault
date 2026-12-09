<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# OSWrapper & JavaScriptBridgeWrapper for all web checks & JS calls

---

## PR Summary

**Title:** Route web checks through mockable wrappers  
**PR:** [#1352](https://github.com/ikostan/SkyLockAssault/pull/1352)  
**Branch:** `use-oswrapper-and-javascriptbridgewrapper-for-all-web-checks-and-js-calls` → `main`  
**Author:** @ikostan  
**Resolves:**

- [#1186 – [TASK] Use OSWrapper and JavaScriptBridgeWrapper for all web checks and JS calls](https://github.com/ikostan/SkyLockAssault/issues/1186)

**Milestone:** Milestone 27.5: Separate test-only web code from production builds  
**Labels:** `refactoring`

### Purpose

Sub-task 2 of #1184, the second step of Milestone 27.5. It covers the "Wrappers are used inconsistently" item in #618.

Most scripts already reached the browser through the mockable `OSWrapper` and `JavaScriptBridgeWrapper`. Eight call sites in four scripts still called the engine directly, so GUT and gdUnit4 could never run their web branches on desktop, and none of them had a unit test:

| File                | Lines on `main` (`1e93cc2`) | Direct call                                                    | What it does                                                    | Who it's for |
|---------------------|-----------------------------|----------------------------------------------------------------|-----------------------------------------------------------------|--------------|
| `main_menu.gd`      | 86–98                       | `OS.get_name()`, `JavaScriptBridge.get_interface()` / `create_callback()` | Registers `startPressed`, `optionsPressed`, `quitPressed`       | Playwright   |
| `main_menu.gd`      | 255                         | `OS.get_name()`                                                | Starts the menu music on the first input                        | Players      |
| `main_menu.gd`      | 381–390                     | `OS.get_name()`, `JavaScriptBridge.eval()`                     | itch.io quit redirect through `window.top`                      | Players      |
| `pause_menu.gd`     | 42–60                       | `OS.get_name()`, `JavaScriptBridge.get_interface()` / `create_callback()` | Registers the four pause callbacks                     | Playwright   |
| `loading_screen.gd` | 14                          | `OS.has_feature("web")`                                        | Minimum load time: 0.3 s on web, 0.2 s elsewhere                | Players      |
| `globals.gd`        | 155                         | `OS.has_feature("web")`                                        | Sets `window.godotInitialized` and `window.currentLogLevel`     | Playwright   |
| `globals.gd`        | 187                         | `OS.has_feature("web")`                                        | Updates `window.currentLogLevel`                                | Playwright   |
| `globals.gd`        | 681                         | `OS.has_feature("web")`                                        | `"web_fallback"` as the device ID for the settings key          | Players      |

All eight now go through `os_wrapper.has_feature("web")` and `js_bridge_wrapper`. Every row has web and non-web unit tests, including the first tests for the quit redirect and `_get_encryption_key()`.

For the player nothing changes: `OS.get_name() == "Web"` and `OS.has_feature("web")` are equivalent in web exports, and the encryption key is built the same way, so existing saves still load.

---

## Confirm-first results

Both points were checked against `main` (`1e93cc2`) before any code changed.

- **1. #1166 and #1169 are closed: confirmed** (closed Nov 19 and Nov 26, 2026). Every line number in #1186 had moved; the current ones are in the table above. The out-of-scope salt-guard checks are now `globals.gd:664` and `:669` (were `:604` / `:609`), and the `main_scene.gd` web check is at `:121` (was `:102`).
- **2. Tests for today's behavior: written first, but only two can run on the old code.** The tests inject wrapper doubles through `os_wrapper` / `js_bridge_wrapper`, which don't exist before this change, so 17 of the first 19 fail at injection on `main`. The two that run on both versions pass on both: WWR-11 (desktop load time is 0.2 s) and WWR-19 (the desktop key is still `sha256(OS.get_unique_id() + salt)`).
- **The issue's table had one wording slip:** the loading-screen row says "shorter minimum load time on web". Web is the longer one (0.3 s vs 0.2 s); the code and tests keep it that way.
- **Baseline on `main`:** GUT 1,437/1,437 (128 scripts, 17,067 asserts); gdUnit4 170/170 (27 suites).

---

## Key Changes

### 1. Globals (`scripts/core/globals.gd`)

- New `var os_wrapper: OSWrapper = OSWrapper.new()`, declared **above** `save_encryption_pass` (Design Decisions). `js_bridge_wrapper` already existed.
- `_ready()`: `window.godotInitialized` / `window.currentLogLevel` are set behind `os_wrapper.has_feature("web")`.
- `_on_setting_changed()`: the `window.currentLogLevel` mirror uses `os_wrapper.has_feature("web")`.
- `_get_encryption_key()`: `if not os_wrapper.has_feature("web"): device_id = OS.get_unique_id()`. The `ci` / `editor` / `debug` salt-guard checks are untouched (out of scope).

### 2. Main Menu (`scripts/ui/menus/main_menu.gd`)

- New `os_wrapper` and `js_bridge_wrapper` members, the same pattern as `options_menu.gd:22-23`.
- `_ready()`: callback registration uses `js_bridge_wrapper.get_interface()` / `create_callback()`.
- `_input()`: the first-input music start uses `os_wrapper.has_feature("web")`.
- `_on_quit_dialog_confirmed()`: the itch.io redirect uses `js_bridge_wrapper.eval()`. The redirect string and the `audio_flush_delay` → ms conversion are unchanged.

### 3. Pause Menu (`scripts/ui/menus/pause_menu.gd`)

- New `os_wrapper` and `js_bridge_wrapper` members, placed above the private `_` members (gdlint `class-definitions-order`).
- `_ready()`: the four callbacks are registered through `js_bridge_wrapper`.

### 4. Loading Screen (`scripts/ui/screens/loading_screen.gd`)

- New `os_wrapper` member.
- The platform check moved from `_init()` into `_apply_platform_min_load_time()`, which `_init()` calls first (Design Decisions).

### 5. Tests

**No test case was removed.**

- **New `test/gut/test_web_wrapper_routing.gd` (22 tests):** one section per table row, every row with a web and a non-web test.
  - WWR-01 / 02, WWR-20 *(CodeRabbit)*: Main Menu registers its three callbacks on web, each window property holding the callback for its own method; nothing off web; nothing when the bridge has no `window`.
  - WWR-03 / 04: the first input starts the music on web only.
  - WWR-05 (3 delays, 2 from CodeRabbit) / 06 / 07: web quit hides the dialog, sends the itch.io redirect with the right delay, and returns without waiting on the native quit timer; off web, no JS and the call waits on that timer; the test bypass still returns first.
  - WWR-08 / 09, WWR-21 *(CodeRabbit)*: the same three cases for the Pause Menu's four callbacks.
  - WWR-10 / 11: 0.3 s on web, 0.2 s off web, and `_init()` applies it.
  - WWR-12 / 13, WWR-22 *(CodeRabbit)*: Globals startup sets both `window` values on web and nothing off web; the log level sent is the saved one, later changes go through the settings listener, and changes during a settings load are not sent.
  - WWR-14 to 16: a log level change updates `window.currentLogLevel` on web only; other settings never do.
  - WWR-17 to 19: the key is built from `"web_fallback"` on web and from `OS.get_unique_id()` off web; the key initializer sees `os_wrapper`.
- **`test/gut/test_menu_window_callbacks.gd`:** header comment only. It said Main and Pause still call `JavaScriptBridge` directly; it now points to WWR-01/08. No test changed.

### 6. Milestone note moved (`files/docs/milestones/`)

`Part_1_Shared_JsArgs_helper_&_log_level_validator_fix.md` moved from `28/` to `27.5/`, unchanged. Mechanical.

---

## Design Decisions

- **`os_wrapper` is declared before `save_encryption_pass` in `globals.gd`.** GDScript runs member initializers in declaration order, and `save_encryption_pass = _get_encryption_key()` now reads `os_wrapper`. Declared next to `js_bridge_wrapper`, as #1186 suggests, it would still be `null` when the key is built, and the Globals autoload would crash at startup. WWR-19 guards the order.
- **`loading_screen.gd` gained one helper, beyond "change nothing else".** The check ran in `_init()`, before a test can inject a double. `_apply_platform_min_load_time()` keeps the logic in one place and lets WWR-10 rerun it with a double.
- **Wrappers as members with defaults, injected by tests before `_ready()`.** Same pattern as Options and Key Mapping, so no new injection mechanism.
- **The native quit itself (`get_tree().quit()`) is not run in unit tests.** It would end the test run. WWR-06 proves the call reaches the native path by checking that it stops at the quit-timer `await` (a pending `GDScriptFunctionState`), with the delay set far beyond the run.
- **WWR-12/13/22 call `_ready()` through `_run_globals_ready()`.** `_ready()` loads the cached `default_settings.tres`, which is also the live `Globals.settings`. The helper turns `enable_debug_logging` off for the call and back on afterwards, both under the live Globals' `_is_loading_settings` guard, so the shared resource and `settings.cfg` are never changed (Review).
- **WWR-05's 0.12575 s case pins today's truncation** (`int()` turns 125.75 into 125 ms), in line with #1186's "no behavior change". Switching to rounding would mean updating that case.

**Behavior changes to expect:** none.

---

## Verification

Run locally with Godot 4.7.1-stable, GUT 9.7.1 and gdUnit4 6.2.0, set up as `gut_tests.yml` and `gdunit4_tests.yml` do. `gdlint`, `gdformat --check` and `validate_gdscript_docs.py` as in CI.

| State                                                          | Result                                                                                         |
|----------------------------------------------------------------|------------------------------------------------------------------------------------------------|
| `main` (`1e93cc2`), full GUT suite                             | 1,437/1,437 (128 scripts, 17,067 asserts)                                                      |
| `main`, gdUnit4                                                | 170/170 (27 suites)                                                                            |
| `main`, new routing suite                                      | 2/19 run (WWR-11, 19, both pass); 17 fail at injection, as expected (Confirm-first)           |
| `8573d03` (refactor), full GUT suite                           | 1,456/1,456: 1,437 + 19 new                                                                    |
| `8573d03`, gdUnit4                                             | 170/170                                                                                        |
| `e7737cc` (review fixes), full GUT suite                       | 1,456/1,456                                                                                    |
| `94c8fc8` (CodeRabbit tests), full GUT suite                   | 1,459/1,459                                                                                    |
| `158bf06` (PR head), full GUT suite                            | 1,459/1,459 (129 scripts, 17,160 asserts): 1,437 + 22 new                                      |
| `158bf06`, gdUnit4                                             | 170/170 (27 suites)                                                                            |
| `158bf06`, `gdlint` / `gdformat --check` (`./scripts`)         | Pass                                                                                           |
| `158bf06`, docstring contract (four changed scripts)           | Pass                                                                                           |
| CI on `158bf06`                                                | Pull Request Pipeline (GUT, gdUnit4, Playwright, Benchmark) **pending** when this note was written; DeepSource, Aikido, Sourcery and CodeRabbit checks green |

**Benchmark:** pending in CI. No new scripts or nodes load at runtime apart from one `OSWrapper` / `JavaScriptBridgeWrapper` instance per menu, so no change is expected.

**Breaking the code on purpose** (local copy at the PR head, undone after each run; `test_web_wrapper_routing.gd`) shows the suite catches it:

| Change                                                                     | Fails                     |
|----------------------------------------------------------------------------|---------------------------|
| Main Menu puts the Options callback on `startPressed`                      | WWR-01                    |
| Main Menu drops its `if _js_window:` guard                                 | WWR-20 (plus a runtime error) |
| Web quit no longer hides the dialog                                        | WWR-05                    |
| Quit delay rounded instead of truncated                                    | WWR-05 (0.12575 s case)   |
| Native quit branch skips its timer and `quit()`                            | WWR-06                    |
| Globals sends the log level before loading saved settings                  | WWR-22                    |
| Globals never connects its settings listener                               | WWR-22                    |
| Shared settings with debug logging on (`e7737cc` vs. the commit before it) | Before: shared log level 3 → 0 and `settings.cfg` rewritten. After: both unchanged |

---

## Review

| Reviewer   | Finding                                                                                                                  | Outcome                                                                                                                                                                                                                |
|------------|--------------------------------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Sourcery   | Medium: misrouted callbacks pass. Every callback was the same `"mock_callback"`, so a swapped window property passed       | Valid. Fixed in `3646db8`: the bridge double tags each callback with its target method; WWR-01/08 check each property. Thread resolved.                                                                                 |
| Sourcery   | Medium: dialog visibility check is vacuous. The dialog was already hidden from `_ready()`                                 | Valid. Fixed in `3646db8`: WWR-05 opens the dialog and checks it's visible before confirming. Thread resolved.                                                                                                         |
| Sourcery   | Medium: native quit path untested. WWR-06 only checked that JS wasn't called                                              | Valid. Fixed in `3646db8`: WWR-06 checks the call stops at the quit-timer `await`; WWR-05 checks the web call doesn't. Thread resolved.                                                                                 |
| CodeRabbit | Minor: WWR-12/13 can change shared saved settings through `_ready()` and the live Globals listener                        | Valid; reproduced (log level 3 → 0, `settings.cfg` rewritten). Fixed in `e7737cc` with `_run_globals_ready()`. CodeRabbit re-checked the fix and resolved the thread.                                                 |
| CodeRabbit | Generated unit tests (`94c8fc8`): two missing-window tests, three WWR-05 delays, the Globals startup-and-listener test    | All kept: each one fails on the bug it targets (Verification). Labeled WWR-20 to 22 with doc comments in `158bf06`.                                                                                                    |
| CodeRabbit | Pre-merge check: Description warning (template sections not filled in)                                                    | To fill in from this note.                                                                                                                                                                                             |
| Sourcery   | Linked-issue check at `158bf06`: 2 of 6 #1186 requirements met, 4 to check by hand                                        | #3 (#1166 / #1169 first): confirmed. #4 (suites): pass locally, CI pending. #5 (benchmark, gdlint): gdlint passes, benchmark pending. #6 (manual itch.io check): to do.                                                |
| DeepSource | Static analysis of `1e93cc2...158bf06` (Python, JavaScript, code formatters)                                              | No issues; grade A.                                                                                                                                                                                                    |
| Aikido     | Security check                                                                                                            | Passed; Deep Review skipped.                                                                                                                                                                                           |
| Qodo       | Reviews paused for this account                                                                                           | No review.                                                                                                                                                                                                             |

---

## Known Limitations / Follow-ups

- **CI was still pending** on `158bf06` when this note was written: Playwright (the full suite uses every Playwright-only row) and the benchmark table still need checking.
- **Manual itch.io check** is still to do: menu music starts on the first click, Quit redirects to the itch.io game page, and settings saved before this change still load (same encryption key).
- **The Playwright-only callbacks and the wrappers still ship in the production build.** Guarding those rows behind the test build is sub-task 6 of #1184; the wrappers make those guards unit-testable.
- **WWR-12/13/22 depend on `Globals._is_loading_settings`,** a private member, to keep the live Globals from saving. Moving settings persistence out of Globals (#1103) would remove the need.
- **Two wrapper-injection helpers in the tests:** `_inject_wrappers()` (`test_menu_window_callbacks.gd`) and `_inject()` (`test_web_wrapper_routing.gd`) do the same job.
- **Out of scope (#1186):** the `main_scene.gd` web check (sub-task 4 removes it), the `globals.gd` salt-guard checks (`ci`, `editor`, `debug`), moving `_get_encryption_key()` out of Globals (#1103).
- **Next in #1184:** #1189 (Playwright test page and preset) and #1192 (test-only JS in test builds) were waiting for this PR.

---

## Reviewer's Guide

### File-Level Changes

| Change          | Details                                                                                                                                                                   | Files                                                                                                     |
|-----------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------|
| Globals.        | <ul><li>`os_wrapper` declared before `save_encryption_pass`.</li><li>Startup, log-level mirror and key device ID use it.</li></ul>                                      | `scripts/core/globals.gd`                                                                                 |
| Main Menu.      | <ul><li>`os_wrapper` / `js_bridge_wrapper` members.</li><li>Callback registration, music start and quit redirect use them.</li></ul>                                     | `scripts/ui/menus/main_menu.gd`                                                                           |
| Pause Menu.     | <ul><li>`os_wrapper` / `js_bridge_wrapper` members above the private ones.</li><li>Callback registration uses them.</li></ul>                                            | `scripts/ui/menus/pause_menu.gd`                                                                          |
| Loading Screen. | <ul><li>`os_wrapper` member.</li><li>`_apply_platform_min_load_time()`, called from `_init()`.</li></ul>                                                                 | `scripts/ui/screens/loading_screen.gd`                                                                    |
| GUT tests.      | <ul><li>`test_web_wrapper_routing.gd` (22 tests, 3 from CodeRabbit).</li><li>`test_menu_window_callbacks.gd`: header comment only.</li></ul>                             | `test/gut/test_web_wrapper_routing.gd`, `test/gut/test_web_wrapper_routing.gd.uid`, `test/gut/test_menu_window_callbacks.gd` |
| Milestone note. | <ul><li>Part 1 moved from `28/` to `27.5/`, unchanged (mechanical).</li></ul>                                                                                            | `files/docs/milestones/27.5/Part_1_Shared_JsArgs_helper_&_log_level_validator_fix.md`                     |

**Where to start:** `globals.gd` (the declaration order is the one non-mechanical change), then `loading_screen.gd`. The two menus are one-for-one call swaps. In the tests, the helpers at the top of `test_web_wrapper_routing.gd` (`_js_double()`, `_assert_registered()`, `_run_globals_ready()`) carry most of the logic.

### Assessment against linked issues

| Issue                                                   | Objective                                                                                                             | Addressed | Explanation                                                                                       |
|---------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------|-----------|---------------------------------------------------------------------------------------------------|
| <https://github.com/ikostan/SkyLockAssault/issues/1186> | No direct `OS.get_name()`, `OS.has_feature("web")` or `JavaScriptBridge.*` calls remain in the four files, apart from the out-of-scope lines | ✅         | Key Changes 1–4. The only `OS.has_feature` calls left are the `ci` / `editor` / `debug` salt guard. |
| <https://github.com/ikostan/SkyLockAssault/issues/1186> | Every row in the table has a unit test for its web and non-web branches                                                | ✅         | Key Change 5; WWR-01 to 22.                                                                       |
| <https://github.com/ikostan/SkyLockAssault/issues/1186> | All GUT, gdUnit4 and Playwright suites pass, with no test cases dropped                                                | ⏳         | GUT 1,459/1,459 and gdUnit4 170/170 locally on `158bf06`; no test removed. Playwright: CI pending. |
| <https://github.com/ikostan/SkyLockAssault/issues/1186> | No benchmark regression; gdlint passes                                                                                 | ⏳         | gdlint passes. Benchmark: CI pending.                                                             |
| <https://github.com/ikostan/SkyLockAssault/issues/1186> | Manual itch.io check: music on first click, quit redirect, saved settings still load                                  | ⏳         | To do.                                                                                            |

---

## Contributors

### Human contribution (@ikostan)

- Filed #1186 from the #618 findings, with the call-site table, the confirm-first steps, the implementation plan and the test list, as sub-task 2 of #1184.
- Picked #1186 as the next task in Milestone 27.5 and opened #1352.
- Pushed the refactor (`8573d03`), the Sourcery fixes (`3646db8`), the CodeRabbit fix (`e7737cc`) and the WWR-20 to 22 labels (`158bf06`); moved the Part 1 note to `27.5/`.
- Replied to the CodeRabbit finding and asked CodeRabbit to generate unit tests.

### Bots / AI contributions

- **@claude (Opus 5.5)**
  - **Confirm-first**
    - Checked that #1166 and #1169 were closed and found every row's new line numbers, including the out-of-scope ones.
    - Wrote the routing tests and ran them on `main` (2 of 19 can run there; both pass).
    - Found that `os_wrapper` must be declared before `save_encryption_pass`, or Globals crashes at startup.
  - **Verification**
    - Set up Godot 4.7.1, GUT 9.7.1 and gdUnit4 6.2.0 the way CI does; ran both full suites on `main`, after each fix and on the PR head; `gdlint`, `gdformat` and the docstring contract locally.
    - Broke the code 8 ways to confirm the tests fail (Verification).
  - **Review**
    - Fixed the three Sourcery findings and confirmed each fix fails on its bug.
    - Reproduced the CodeRabbit finding, fixed it and drafted the thread reply.
    - Reviewed CodeRabbit's generated tests (ran them, confirmed each catches its bug) and proposed the WWR-20 to 22 labels.
    - Drafted this note.
- **@coderabbitai**
  - Found that WWR-12/13 could change shared saved settings (Minor); re-checked the fix and resolved the thread.
  - Generated 3 tests and 2 extra WWR-05 delays (`94c8fc8`).
  - Release-notes summary; flagged the unfilled PR description (pre-merge check).
- **@sourcery-ai**
  - Raised three Medium test-strength findings (misrouted callbacks, vacuous dialog check, untested native quit); all fixed.
  - Posted the reviewer's guide and the linked-issue check (2 of 6 at `158bf06`, 4 to check by hand).
- **@deepsource-io**
  - Static analysis of `1e93cc2...158bf06` (Python, JavaScript, code formatters): no issues, grade A.
- **@github-actions**
  - Release Drafter updated the draft release notes on each push.
