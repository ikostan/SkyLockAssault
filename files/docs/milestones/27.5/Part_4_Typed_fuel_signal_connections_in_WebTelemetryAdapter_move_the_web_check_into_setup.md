<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# Typed fuel signal connections in WebTelemetryAdapter; move the web check into setup()

---

## PR Summary

**Title:** Guard telemetry setup on non-web platforms  
**PR:** [#1357](https://github.com/ikostan/SkyLockAssault/pull/1357) (squash-merged as `cc77fb3`)  
**Branch:** `typed-fuel-signal-connections-in-webtelemetryadapter-move-the-web-check-into-setup` → `main`  
**Author:** @ikostan  
**Resolves:**

- [#1188 – [TASK] Typed fuel signal connections in WebTelemetryAdapter; move the web check into setup()](https://github.com/ikostan/SkyLockAssault/issues/1188)

**Milestone:** Milestone 27.5: Separate test-only web code from production builds  
**Labels:** `web`, `testing`, `refactoring`

### Purpose

Sub-task 4 of #1184 and the last task of its Phase 1 (cleanup). It covers the "string-based connect and extra web check" item in #618.

`WebTelemetryAdapter` connected to `FuelResource.fuel_changed` by name, and `main_scene.gd` had to know the adapter only works on web:

| Finding                       | Where on `main` (`52362ed`)                                                               | Before                                                                                                                          |
|-------------------------------|-------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------|
| String-based signal calls     | `web_telemetry_adapter.gd` `setup()` (`:39-40`), `teardown()` (`:50-52`)                  | `is_connected("fuel_changed", ...)`, `connect("fuel_changed", ...)`, `disconnect("fuel_changed", ...)`: a typo only fails at runtime |
| Web check outside the adapter | `main_scene.gd:121`                                                                       | `main_scene` called `setup()` only when `OS.has_feature("web")`; the adapter also checks web in `_ready()` and frees itself     |

The scene check wasn't redundant: off web, `_ready()` queues the adapter for deletion, but it stays valid until the end of the frame, so without the check `setup()` would still connect and run one `eval()` on desktop. The check now lives at the start of `setup()`, so `main_scene` calls `setup()` on every platform and the parser checks the signal name.

---

## Confirm-first results

- **#1151 is merged: confirmed.** It closed with PR #1256 (`class_name WebTelemetryAdapter`, `WebTelemetryAdapter.new()` in `main_scene.gd`).
- **Line numbers re-checked against `main` (`52362ed`).** The adapter lines in #1188 were off by one (`:38-39` → `:39-40`, `:49-51` → `:50-52`). The `main_scene.gd` check had moved from `:102` to `:121`; the untyped `load()` at `:95` is gone (#1151).

---

## Key Changes

### 1. Adapter (`scripts/system/web_telemetry_adapter.gd`)

- **Typed signal:** `setup()` and `teardown()` use `_fuel_resource.fuel_changed.is_connected()`, `.connect()` and `.disconnect()`. No `"fuel_changed"` string is left in the file.
- **Web check in `setup()`:** after `teardown()`, `setup()` returns when `os_wrapper.has_feature("web")` is false. A comment explains the end-of-frame window it covers.
- **Doc comment:** `setup()` now states it does nothing off web, so callers don't need their own check.
- `_ready()`, `_exit_tree()` and `_on_fuel_changed()` are unchanged.

### 2. Main scene (`scripts/core/main_scene.gd`)

- The `if OS.has_feature("web"):` around `web_telemetry_adapter.setup(player.fuel_resource)` is removed; the step comment says the adapter ignores the call off web.

### 3. Tests

**No test case was removed.** GUT went from 1,471 to 1,474 tests.

- **`test/gut/test_web_telemetry_adapter.gd`: 21 tests (19 kept unchanged, 2 new).**
  - New: `test_native_setup_does_not_connect_or_publish`. A native adapter is queued for deletion but still valid; `setup()` leaves no connection on `fuel_changed`, keeps no resource and writes nothing to the browser.
  - New from CodeRabbit (`f381f16`): `test_setup_off_web_disconnects_previous_resource_without_binding_replacement`. An adapter bound on web, then set up again off web, drops the old resource and doesn't bind the new one.
- **`test/gut/test_main_scene_web_telemetry.gd`: 2 tests (1 kept unchanged, 1 new).**
  - New from CodeRabbit (`f381f16`): `test_main_scene_passes_player_fuel_when_adapter_reports_web`. It gives the adapter mocked `OSWrapper` (web on) and `JavaScriptBridgeWrapper` through `child_entered_tree`, before the adapter's `_ready()`, so the scene's web path runs on desktop CI. It checks the adapter is kept, connected to the player's `FuelResource`, and writes `window.currentFuel` with the current fuel.
  - `e754521` adds `assert_called_count(mock_bridge.eval, 1)` to it: the scene writes the initial value exactly once.

---

## Design Decisions

- **The web check comes after `teardown()`, not before it.** A `setup()` call off web still drops any earlier binding, as #1188 specifies. CodeRabbit's adapter test pins this order.
- **The check uses `os_wrapper`, not `OS.has_feature()`,** like `_ready()` and the rest of the web code since #1186, so GUT can mock it.
- **`_ready()` still frees the adapter off web.** Moving the check into `setup()` replaces only the caller's check; native builds still keep no adapter after the first frame.
- **The scene-level web test injects mocks through `child_entered_tree`.** This runs the real `main_scene` wiring on desktop CI without changing the host platform. Before this PR, the web branch of `test_main_scene_web_telemetry.gd` only ran in a web build, which GUT never does.
- **`assert_called_count` instead of `assert_call_count`.** The second is deprecated in GUT 9.7.1 and takes no message argument.
- **Out of scope (#1188):** `class_name` and typed instantiation (#1151); creating the adapter only in the test build (#1192, Phase 2 of #1184).

**Behavior changes to expect:**

- None. On web, the adapter connects and publishes `window.currentFuel` as before. Off web, it doesn't connect, publishes nothing and frees itself.

---

## Verification

Run locally with Godot 4.7.1-stable, GUT 9.7.1 and gdUnit4 v6.2.0, set up as `gut_tests.yml` and `gdunit4_tests.yml` do; `gdlint` and `gdformat --check` (gdtoolkit 4.x) as in CI. The code in `fab36a8` is byte-for-byte the code tested locally.

| State                                                    | Result                                                                                             |
|----------------------------------------------------------|----------------------------------------------------------------------------------------------------|
| `fab36a8` (refactor + native-setup test), telemetry suites | Adapter 20/20, main scene 1/1                                                                     |
| `fab36a8`, full GUT suite                                | 1,472/1,472 (129 scripts, 17,405 asserts)                                                          |
| `fab36a8`, gdUnit4                                       | 170/170 (27 suites)                                                                                |
| `fab36a8`, `gdlint` / `gdformat --check` (`./scripts`)   | Pass                                                                                               |
| `f381f16` (CodeRabbit tests), telemetry suites           | Adapter 21/21, main scene 2/2                                                                      |
| CI on `fab36a8`, `f381f16` and `e754521`                 | GUT, gdUnit4, gdlint, docstring contract, Playwright (Core Web Flows, CI & Security), Benchmark Web and Desktop: all pass on each commit |
| CI on `e754521` (PR head)                                | GUT 1,474/1,474 (17,415 asserts); gdUnit4 170/170; Core Web Flows 73/73, including `fuel_depletion_test.py` (reads `window.currentFuel`) |
| Benchmark on `e754521`                                   | Web and Desktop: 0 regressions, 0 warnings                                                         |

**Breaking the code on purpose** (local copy, undone after each run) shows the tests catch it:

| Change                                                          | Fails                                                                                   |
|-----------------------------------------------------------------|-----------------------------------------------------------------------------------------|
| The web check removed from `setup()` (old adapter)              | `test_native_setup_does_not_connect_or_publish` (connects and publishes `[100.0, 40.0]`) |
| The web check moved above `teardown()`                          | `test_setup_off_web_disconnects_previous_resource_without_binding_replacement` (`[100.0, 40.0]`) |
| The old `OS.has_feature("web")` check put back in `main_scene`  | `test_main_scene_passes_player_fuel_when_adapter_reports_web`                           |
| `setup()` writes the initial value to the browser twice         | `test_main_scene_passes_player_fuel_when_adapter_reports_web`, only after `e754521` ("called [2] times") |

---

## Review

| Reviewer   | Finding                                                                                                  | Outcome                                                                                                                                                                    |
|------------|----------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Sourcery   | Review of `fab36a8`: no comments                                                                         | Nothing to change.                                                                                                                                                         |
| Sourcery   | Linked-issue check at `e754521`: 5 of 6 #1188 requirements met, 1 to check by hand (GUT, gdUnit4, Playwright, benchmark, gdlint) | #6: all pass in CI on `e754521` (Verification).                                                                                                    |
| CodeRabbit | Generated unit tests (`f381f16`): the off-web rebinding test and the scene-level web test                 | Both kept: each fails on the bug it targets. The scene test passed with a double write, so `e754521` adds a call-count check.                                              |
| CodeRabbit | Code review                                                                                              | Not run: the free OSS review limit was reached.                                                                                                                             |
| CodeRabbit | Pre-merge check: Description check failed (template sections not filled in)                               | Not fixed before merge. The PR description can be filled in from this note.                                                                                                |
| DeepSource | Static analysis of `52362ed...e754521`                                                                   | No issues; grade A. AI review runs only on demand and wasn't requested.                                                                                                    |
| Aikido     | Security check                                                                                           | Passed; Deep Review skipped.                                                                                                                                                |
| Qodo       | Reviews paused for this account                                                                          | No review.                                                                                                                                                                  |

---

## Known Limitations / Follow-ups

- **This note was added after the merge** (follow-up docs PR). The PR template's "Milestone note added" item was left unchecked at merge time.
- **The PR description still holds the empty template.** It can be filled in from this note.
- **The adapter still ships in the production build.** `main_scene` creates it on every platform, and on web it publishes `window.currentFuel` for Playwright. Creating it only in the test build (`ci`) is sub-task 6c (#1192).
- **The scene-level web test depends on how the adapter is created.** It injects mocks when the adapter enters the tree as a direct child of `MainScene`. #1192 changes how the adapter is created, so update this test there.
- **Next in #1184:** Phase 1 (#1185–#1188) is done. #1189 (test page and `Web_test` preset) can start; #1190, #1191 and #1192 wait for it, and #1193 waits for all four.

---

## Reviewer's Guide

### File-Level Changes

| Change              | Details                                                                                                                                       | Files                                       |
|---------------------|-----------------------------------------------------------------------------------------------------------------------------------------------|---------------------------------------------|
| Telemetry adapter.  | <ul><li>Typed `fuel_changed` connect, check and disconnect.</li><li>`setup()` returns off web, after `teardown()`.</li></ul>                     | `scripts/system/web_telemetry_adapter.gd`   |
| Main scene.         | <ul><li>Web check around `setup()` removed.</li></ul>                                                                                         | `scripts/core/main_scene.gd`                |
| Adapter tests.      | <ul><li>19 cases unchanged; native setup test; off-web rebinding test (CodeRabbit).</li></ul>                                                  | `test/gut/test_web_telemetry_adapter.gd`    |
| Scene tests.        | <ul><li>Existing case unchanged; web path with mocked wrappers (CodeRabbit), with a one-write check.</li></ul>                                 | `test/gut/test_main_scene_web_telemetry.gd` |

**Where to start:** `setup()` in `web_telemetry_adapter.gd` (the only logic change), then the two-line change in `main_scene.gd`. In the tests, `test_main_scene_passes_player_fuel_when_adapter_reports_web` is the one that covers the scene change on desktop.

### Assessment against linked issues

| Issue                                                   | Objective                                                                | Addressed | Explanation                                                                                           |
|---------------------------------------------------------|--------------------------------------------------------------------------|-----------|-------------------------------------------------------------------------------------------------------|
| <https://github.com/ikostan/SkyLockAssault/issues/1188> | No string-based `"fuel_changed"` calls remain in `web_telemetry_adapter.gd` | ✅         | Key Change 1.                                                                                         |
| <https://github.com/ikostan/SkyLockAssault/issues/1188> | `main_scene.gd` has no web check around `setup()`                         | ✅         | Key Change 2; the scene-level web test fails if the check comes back.                                 |
| <https://github.com/ikostan/SkyLockAssault/issues/1188> | `setup()` does nothing off web                                            | ✅         | Key Change 1; `test_native_setup_does_not_connect_or_publish`.                                        |
| <https://github.com/ikostan/SkyLockAssault/issues/1188> | All GUT, gdUnit4 and Playwright suites pass, with no test cases dropped    | ✅         | CI on `e754521`: GUT 1,474/1,474, gdUnit4 170/170, Core Web Flows 73/73. No test removed.             |
| <https://github.com/ikostan/SkyLockAssault/issues/1188> | No benchmark regression; gdlint passes                                    | ✅         | Benchmark Web and Desktop: 0 regressions. gdlint passes locally and in CI.                            |

---

## Contributors

### Human contribution (@ikostan)

- Filed #1188 from the #618 findings, with the findings table, the confirm-first step, the implementation plan and the test list, as sub-task 4 of #1184.
- Picked #1188 as the next task in Milestone 27.5 and opened #1357 with the refactor and the native-setup test (`fab36a8`).
- Requested CodeRabbit's unit-test generation (`f381f16`).
- Added the one-write check to the scene-level web test (`e754521`).
- Merged #1357 (squash, `cc77fb3`), closing #1188.

### Bots / AI contributions

- **@claude (Opus 5.5)**
  - **Confirm-first**
    - Confirmed #1151 was merged (PR #1256) and found the moved line numbers.
  - **Implementation**
    - Wrote the typed signal calls, the web check in `setup()`, the `main_scene.gd` change and `test_native_setup_does_not_connect_or_publish` (committed as `fab36a8`).
  - **Verification**
    - Set up Godot 4.7.1, GUT 9.7.1 and gdUnit4 v6.2.0 the way CI does; ran gdlint, gdformat, the full GUT suite and every gdUnit4 suite.
    - Confirmed the new native-setup test fails on the old adapter.
  - **Review**
    - Reviewed CodeRabbit's generated tests: ran them and broke the code 3 ways to confirm each catches its bug.
    - Found that the scene-level test passed with a double browser write and proposed the `assert_called_count` check (applied in `e754521`), after confirming `assert_call_count` is deprecated in GUT 9.7.1.
    - Drafted this note from the PR, the review comments and the CI logs.
- **@coderabbitai**
  - Generated the off-web rebinding test and the scene-level web test (`f381f16`).
  - Release-notes summary; flagged the unfilled PR description (pre-merge check). Its code review hit the free OSS limit.
- **@sourcery-ai**
  - Reviewed `fab36a8` with no comments.
  - Posted the PR summary, the reviewer's guide and the linked-issue check (5 of 6 at `e754521`, 1 to check by hand).
- **@deepsource-io**
  - Static analysis of `52362ed...e754521`: no issues, grade A.
- **@github-actions**
  - Release Drafter updated the draft release notes on each push.
