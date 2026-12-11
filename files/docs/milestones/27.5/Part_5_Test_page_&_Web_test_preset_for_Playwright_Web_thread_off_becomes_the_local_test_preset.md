<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# Test page and Web_test preset for Playwright; Web_thread_off becomes the local test preset

## PR Summary

**Title:** Test page and web test preset for playwright web thread off becomes the local test preset  
**PR:** [#1359](https://github.com/ikostan/SkyLockAssault/pull/1359) (open)  
**Branch:** `test-page-and-web_test-preset-for-playwright-web_thread_off-becomes-the-local-test-preset` → `main`  
**Author:** @ikostan  
**Resolves:**

- [#1189 – [TASK] Test page and Web_test preset for Playwright; Web_thread_off becomes the local test preset](https://github.com/ikostan/SkyLockAssault/issues/1189)

**Milestone:** Milestone 27.5: Separate test-only web code from production builds  
**Labels:** `web`, `testing`, `CI/CD`, `refactoring`, `python`, `QA`, `playwright`

### Purpose

Sub-task 5 of #1184 and the first task of its Phase 2. All three web presets used `custom_shell.html`, which holds both the player page (GPU warning, loading screen, boot code) and the invisible test overlay that Playwright drives. Before sub-task 7 (#1193) can strip the overlay from the player page, the test builds need a page of their own.

This PR adds that page (`test_shell.html`) and a new preset, `Web_test`: a threads-on copy of the player preset `Web`. CI used to test only the threads-off build, which players never get. Threads change how this game runs: Stream audio playback mixes on its own thread, the loading and splash screens load scenes on real threads, and `patch_index_js.sh` only patches threaded exports. The threaded build stalls on GitHub's free 4-CPU runner, so CI runs the full Playwright suite on `Web_thread_off` and a boot check on `Web_test` (see [CI finding](#ci-finding-threaded-build-on-a-4-cpu-runner)).

| Preset | Threads | HTML page | Feature tag | Used for |
|---|---|---|---|---|
| `Web` | on | `custom_shell.html` | none | Players (itch.io). Unchanged. |
| `Web_test` (new) | on | `test_shell.html` | `ci` | Threaded Boot Check in CI (7 tests) |
| `Web_thread_off` | off | `test_shell.html` (was `custom_shell.html`) | `ci` (was none) | Full Playwright suite, in CI and locally |
| `Web_benchmark` | off | `custom_shell.html` | `benchmark` | Benchmark. Unchanged. |

The PR also carries the milestone note for #1188 (Part 4, added after #1357 merged).

---

## Confirm-first results

- **#1185–#1188 are merged: confirmed** (all four closed).
- **`custom_shell.html` changed since `3aa0228`:** one line. `:387` now guards `window.optionsBackPressed` before calling it. The line count didn't change, so every line number in #1189 still holds; `test_shell.html` copies the current version.
- **`browser_test.yml` line numbers moved:** the "Refactor Suite" shard was removed (#1194). The real lines are 59, 69, 73, 78, 83, 87, 98, 130, 134, 204, 303, 304, 319 and 384 (the issue listed 134, 138, 208, 307, 308, 323, 388 for the last seven).
- **Issue text corrections:** the server check is at `test_browser_test_workflow.py:64`, not `:63`. The CSS part covers two ranges, so the four test-only parts need five marker pairs.
- **First Playwright run on `Web_test` locally (step 3): passed.** `audio_flow`, `back_flow` (2 tests), `difficulty_flow` and `difficulty_integration`, 5/5 in 42.9 s on Windows 11 (Python 3.14.6, Playwright 0.9.0 plugin), served by `serve_web_export.py`. That PC has all its cores and a real GPU. On the 4-CPU GitHub runner, which has no GPU, the same tests failed (see [CI finding](#ci-finding-threaded-build-on-a-4-cpu-runner)).

---

## Key Changes

### 1. Test page (`test_shell.html`, new)

- An exact copy of `custom_shell.html` with each test-only part wrapped in markers for #1193's drift check: `<!-- TEST-ONLY:START -->` … `<!-- TEST-ONLY:END -->` in HTML, `/* TEST-ONLY:START */` … `/* TEST-ONLY:END */` in CSS and JS. Each marker sits on its own line.
- Five marker pairs cover the four parts: the test-button CSS (two ranges), the 40 overlay buttons, sliders and checkboxes, `window.godotInitialized = true;`, and the click and change handlers.
- Removing the 10 marker lines gives back `custom_shell.html` exactly, apart from one difference: `test_shell.html` ends with a newline and `custom_shell.html` doesn't.

### 2. Export presets (`export_presets.cfg`)

- **New `[preset.3]` `Web_test`:** a copy of `Web` (threads on, PWA on, same filters) with only `name`, `custom_features="ci"`, `export_path="export/web_test/index.html"` and `html/custom_html_shell="res://test_shell.html"` changed. It is appended, so the existing preset numbers don't change.
- **`Web_thread_off`:** `html/custom_html_shell` → `res://test_shell.html`, `custom_features` → `"ci"`. Nothing else changes.
- `Web` and `Web_benchmark` are unchanged.

### 3. CI workflows

**`.github/workflows/browser_test.yml`**

- **Build:** one Godot run exports both `Web_thread_off` and `Web_test`. Flatten, `patch_index_js.sh` and the build manifest run for both, and `Web_test` is uploaded as its own artifact, `godot-web-test-build`.
- **Shards:** Core Web Flows (73 tests) and CI & Security stay on `Web_thread_off`. The new **Threaded Boot Check** runs 7 boot-level tests on `Web_test`: `load_main_menu`, `no_error_logs`, `validate_clean_load` and `splash_transition_flow` (4). It also tests the patched `index.js` that players get.
- Each shard's artifact and export directory come from the matrix. Scripts read the directory as `$EXPORT_DIR`, not as `${{ }}` inside the script.
- **Build manifest:** `github.sha` and `inputs.godot_version` now reach the script as `COMMIT_SHA` and `GODOT_VERSION` env vars (Aikido template-injection finding).
- The `inject_ci_flag.py` step stays.
- The local tools stay on `Web_thread_off`: `run_browser_tests.sh`, `run_pipeline.sh`, `infra/docker-compose.yml` and the default export directory in `serve_web_export.py`.

**`.github/workflows/lint_test_on_pull.yml`**

- New `web_shell` filter (`'*.html'` at the project root, `export_presets.cfg`). A PR that only changes `custom_shell.html`, `test_shell.html` or the presets now runs the browser tests.

### 4. Other files

- `.gitignore`: `export/web_test/**`.
- `files/docs/Performance_Benchmark_Guide.md`: the Step 4 paragraph no longer says `Web_thread_off` is unchanged, and lists all four web presets in a table.
- `files/docs/milestones/27.5/Part_4_...md`: the milestone note for #1188 (`bc18f4a`).
- `workspace/scan_project.py`: module and function docstrings (DeepSource PY-D0003), and a trailing slash on the path is now ignored (CodeRabbit).
- `tests/load_main_menu_test.py`: the failure message reuses `log_file` (DeepSource FLK-E501, #1363).
- `tests/ci/test_docstrings_workflow.py`, `tests/ci/test_update_gdscript_docs.py`: two helpers end with `raise AssertionError` instead of `pytest.fail` (DeepSource PYL-R1710).

### 5. Tests (`tests/ci`)

**No test case was removed.** 58 new tests; `test_browser_test_workflow.py` went from 27 to 43 and `test_pr_path_filters.py` from 48 to 60.

- **`tests/ci/test_web_test_preset.py` (new): 19 tests.**
  - `Web_test` matches `Web` in every setting except the four allowed ones; it keeps threads on and its own export path.
  - `Web_test` and `Web_thread_off` use `res://test_shell.html` and `ci`; `Web` and `Web_benchmark` use `res://custom_shell.html`; `Web` never has `ci`.
  - `Web_thread_off` keeps threads off and `export/web_thread_off/index.html` (from @coderabbitai, `11b42fb`).
  - `export/web_test/**` is gitignored.
  - Markers: paired and not nested, alone on their line, `<!-- -->` in HTML and `/* */` inside `<style>`/`<script>`; each of the four parts is inside a pair; the GPU warning, loading screen and boot code are outside every pair.
  - `test_every_reference_to_an_overlay_element_is_inside_markers`: collects the 40 IDs declared in the marked HTML and fails on any line outside the markers that names one (`id=`, `getElementById(...)`, `#id` CSS).
  - `test_itch_deploy_exports_only_the_salted_player_preset`: `deploy_to_itch.yml` exports only `Web`, runs `inject_salt.sh` before the export, never names a test or benchmark preset and never runs `inject_ci_flag.py`.
- **`tests/ci/test_browser_test_workflow.py`: 27 → 43 tests.**
  - Rewritten, not dropped: the server check (`:64`) splits the command with `shlex` and asserts the exact argument list, now `"$EXPORT_DIR"`, and checks the job's `EXPORT_DIR` env.
  - New: `test_ci_builds_both_test_presets` and `test_each_shard_downloads_and_serves_its_own_build` (3 cases).
  - New: `test_boot_check_files_do_not_drive_the_menus` (4 cases).
  - The shard matrix check expects 3 suites, and each pattern in a shard must match files.
  - From @coderabbitai (`11b42fb`), extended: the manifest test runs the real manifest and validation steps in 6 cases (3 for each export), passes the values as env and checks the written JSON. A current manifest passes, a wrong commit fails, and the other export's manifest doesn't count.
  - New: `test_manifest_step_takes_its_values_from_env`.
- **`tests/ci/test_pr_path_filters.py`: 48 → 60 tests.** The `web_shell` filter's patterns and output, every trigger in the `browser_tests` condition, and which paths run or skip the job.
- **`tests/ci/test_web_test_shell.py` (new, from @coderabbitai, `11b42fb`): 11 tests.** It loads `test_shell.html` in Chromium with a stubbed Godot engine, so it needs no game build and no server. It covers:
  - the ready flag appears only after the engine starts;
  - a failed start shows the refresh alert;
  - the GPU warning holds the start until dismissed (click, Enter, Space; Escape doesn't dismiss) and can't start the game twice;
  - a missing GPU context or a failed GPU probe doesn't block the start;
  - progress percentages are valid and capped at 100%;
  - the overlay controls pass numbers, indexes and true/false values;
  - the guarded handlers don't throw before Godot registers them.
- **Experiment, `d4dc572`, reverted in `9b6531e4`:** every `Profiler.startPreciseCoverage` call in 11 Playwright test files and `tests/test_utils.py` had switched from `"detailed": True` to `"detailed": False`. Function-level coverage didn't fix CI, so all 20 calls are back to `"detailed": True`.

---

## Design Decisions

- **CI boots a threads-on copy of `Web`, not `Web` itself.** `Web_test` differs only in the page, the `ci` tag and the export path, and a test fails if any other setting drifts. Exporting `Web` with `ci` added would risk shipping a test build.
- **Full suite on `Web_thread_off`, boot check on `Web_test`,** @ikostan's choice after the Docker runs. The threaded build needs more than 4 CPUs without a GPU, and GitHub's larger runners aren't free and aren't offered on personal accounts. A boot check still catches a threaded player build that stops loading, and the full threaded suite runs locally with Docker at 8 or more CPUs.
- **Local runs stay on `Web_thread_off`,** as #1189 decided, so local tools, docker-compose and headed runs don't change.
- **`ci` is saved in both test presets, not only injected.** `inject_ci_flag.py` adds it in CI and in the local scripts anyway; saving it also covers exports made from the editor. @sourcery-ai flagged that `ci` skips the missing-salt guard in `Globals._get_encryption_key()`. That only matters if a test build is shipped, so the PR adds a test that the itch.io deploy exports only `Web`, with the real salt and without `ci`.
- **Markers on their own lines,** so #1193 can strip whole lines and compare the result with `custom_shell.html`.
- **The overlay-reference test derives its ID list from the marked HTML,** so a new test button is covered without editing the test.
- **Out of scope (#1189):** removing the overlay from `custom_shell.html` and the drift check (#1193); guarding the test-only GDScript behind `ci` (#1190–#1192); matching `Web_benchmark` to the player build; fixing game bugs that the threaded run finds (separate issues).

**Behavior changes to expect:**

- None for players: the `Web` preset and `custom_shell.html` are unchanged.
- CI adds one shard, Threaded Boot Check, about 1 minute on its own runner. Core Web Flows and CI & Security run as before, on `Web_thread_off`. Codecov gets a new Playwright flag, `playwright-boot`, for the threaded build's coverage. The existing `playwright-core` and `playwright-ci` flags don't change.
- A PR that only changes `*.html` at the project root or `export_presets.cfg` now runs the browser tests.

---

## Verification

| State | Result |
|---|---|
| Local, `tests/ci` (affected files) | 171 passed: `test_web_test_preset`, `test_browser_test_workflow`, `test_docker_compose_config`, `test_ci_flag_injection`, `test_web_asset_delivery`, `test_nginx_config`, `test_playwright_diagnostics`, `test_pr_path_filters` |
| Local, branch at `ca821d7` | `test_web_test_preset` 19/19, `test_browser_test_workflow` 31/31, `test_web_test_shell` 11/11 |
| Local, all of `tests/ci` (latest) | 1,322 tests: 1,321 pass; `test_injection_readonly_file` fails only because the workspace runs as root |
| Local, Playwright on `Web_test` (Windows 11) | 5/5 passed in 42.9 s (`audio_flow`, `back_flow` ×2, `difficulty_flow`, `difficulty_integration`) |
| Docker on @ikostan's PC, full suite on `Web_test`, 16 CPUs, no GPU | 67/73: 3 setup failures (missing `custom_shell.html`), 3 game-start stalls (#1364). Reruns of the 3 stall tests: 8 of 9 passed |
| Docker on @ikostan's PC, 4 tests, no GPU | `Web_test`: fails at 4 CPUs, passes at 8 (36 s) and 16 (33 s). `Web_thread_off`: passes at 4 (55 s) |
| Lint | black, flake8, pydocstyle and yamllint pass on the changed files; markdownlint passes on the docs |
| CI, all PR commits | Build Web Artifact, CI & Security shard, CI Injection Tests, Markdown Lint, YAML Lint: pass |
| CI, Core Web Flows on `Web_test` (before the fix) | Failed on every run that finished it: `6e64859`, `df471ce`, `933503d`, `133e35d`, `d4dc572`, `24e37f8`, `689a2bc`, `984de2b` |
| CI, Core Web Flows on `Web_thread_off` (`f23b02a5`) | 73/73 passed in 12 m 9 s |
| CI, run #3433 (`390d20ea`) | All green: Build Web Artifact (both presets), Core Web Flows, CI & Security, Threaded Boot Check (54 s), Performance Benchmark |

**Breaking the code on purpose** (local copy, undone after each run) shows the new tests catch it:

| Change | Fails |
|---|---|
| `variant/thread_support=false` in `Web_test` | parity test, threads test |
| END marker after `window.godotInitialized` removed | pairing test, every part test, player-parts test |
| HTML comment marker inside `<script>` | comment-syntax test |
| `mute-music` handler moved below the markers | `test_every_reference_to_an_overlay_element_is_inside_markers` only |
| `#audio-back-button` CSS moved out of its block | part test (CSS) and the overlay-reference test |
| Deploy exports `Web_test` / skips `inject_salt.sh` / runs `inject_ci_flag.py` | `test_itch_deploy_exports_only_the_salted_player_preset` (each case) |
| Server directory `export/web_test_old`, `export/web_test/` or missing | `test_start_server_step_registers_wasm_mime_and_optimized_handler` (each case) |

### CI finding: threaded build on a 4-CPU runner

- **What failed:** on `Web_test`, Core Web Flows timed out on `wait_for_function` (10 s) once tests opened the menus. The next slow test hit pytest's 30 s limit, and `--timeout-method=thread` ended the run.
- **What the trace showed** (`test_audio_flow`, run `48635006337`): Godot started in 2.8 s ("multi-threaded"), then the page slowed to about 5 frames per second; `window.optionsPressed` never appeared.
- **Ruled out:** detailed V8 coverage (`d4dc572`, reverted) and CodeRabbit's tests (they run in the CI & Security shard).
- **Cause, found with Docker on @ikostan's PC** (same export, same `serve_web_export.py`): the threaded build needs more than 4 CPUs without a GPU. Chromium draws WebGL on the CPU, and the build's worker threads compete with it. Server headers were fine.

  | Build | 4 CPUs | 8 CPUs | 16 CPUs |
  |---|---|---|---|
  | `Web_test` (threads on) | fails | passes (36 s) | passes (33 s) |
  | `Web_thread_off` | passes (55 s) | - | - |

- **Fix:** the full suite runs on `Web_thread_off` again (`f23b02a5`), and the Threaded Boot Check runs 7 boot-level tests on `Web_test` (`390d20ea`). The finding is recorded in #1189.

---

## Review

| Reviewer | Finding | Outcome |
|---|---|---|
| Sourcery | Medium: `ci` in the test presets skips the missing-salt guard (`export_presets.cfg:59`, `:157`) | Kept `ci` as #1189 decided; added `test_itch_deploy_exports_only_the_salted_player_preset`. |
| Sourcery | Medium: test bridges remain in `custom_shell.html` | By design: removal is #1193, after #1190–#1192 stop the GDScript using those elements in the player build. |
| Sourcery | Low: benchmark guide and Part 4 note describe the old preset state | Benchmark guide fixed (`dfaeeac`). Part 4 left as is: it records the state when #1188 merged. |
| Sourcery | Medium: unmarked test handlers pass the marker test (it sampled lines) | Fixed: `test_every_reference_to_an_overlay_element_is_inside_markers`. |
| Sourcery | Medium: a server path with `export/web_test` as a prefix passes | Fixed: exact argument check with `shlex`. |
| Sourcery | Medium ×3: missing parity, shell and marker checks (on `9e34048`) | `9e34048` had overwritten `test_web_test_preset.py` with the workflow tests; `b242f2e` restored the file. |
| Sourcery | Linked-issue check at `df471ce`: 6 of 10 met, 4 to check by hand | The 4 by-hand items are the Playwright, benchmark and manual runs. Core Web Flows passes since `f23b02a5`. |
| CodeRabbit | Generated unit tests (`11b42fb`): shell tests, manifest test, `Web_thread_off` test | All kept: reviewed, and they pass. |
| CodeRabbit | Pre-merge check: Description check failed | Open: the PR description still holds the empty template. It can be filled in from this note. |
| DeepSource | Static analysis of `cc77fb3...133e35d`: docstring missing for `record_transfer` | Fixed in `133e35d`. |
| DeepSource | Autofix (Black and isort) | Applied by the bot: `6e64859`, `df471ce`, `933503d`, `ca821d7`. |
| CodeRabbit | Minor: restore block-level coverage (`audio_flow_test.py:63`) | Fixed: experiment reverted (`9b6531e4`). |
| CodeRabbit | Minor: byte-equality claim in this note | Fixed: reworded, the final newline is named (`2a5d1381`). |
| CodeRabbit | Minor: a trailing slash breaks `scan_project.py`'s indentation | Fixed (`74876533`), then reworked after CodeRabbit's follow-up below. |
| CodeRabbit | Minor: `normpath` changes the folder for `link/..` paths | Fixed: depth from `relpath`, `startpath` left as given (`6a43888b`). |
| CodeRabbit | Outside diff: fix the threaded CI failure before switching presets | Fixed: full suite on `Web_thread_off` (`f23b02a5`), boot check on `Web_test` (`390d20ea`). |
| DeepSource | PY-D0003: missing docstrings in `scan_project.py` | Fixed (`689a2bc`). |
| DeepSource | FLK-E501: long line in `load_main_menu_test.py` (#1363) | Fixed (`984de2b`). |
| DeepSource | PYL-R1710: inconsistent returns in two test helpers | Fixed: `raise AssertionError` (`71ccb44`). |
| DeepSource | PTC-W0063: `next()` without a default in the new shard test | Fixed (`348fab15`). |
| Aikido | Critical: template injection in the build-manifest step | Fixed: values passed as `COMMIT_SHA` / `GODOT_VERSION` env vars (`06b15ba9`). The rest of the step list stays in #1242. |
| Aikido | PR check (code) | Passed; Deep Review skipped. |
| Aikido | Repository scan of `main`, reviewed during this PR (not caused by it) | Template injection: snoozed, tracked in #1232 and #1242. Unpinned `snyk/actions/setup@master`: snoozed, tracked in #1235. Docstring bot permissions: new issue #1360. Unverified GUT and gdUnit4 downloads: new issue #1361. Test salts in `workspace/test_injection.sh` and `tests/ci/test_salt_injection.py`: ignored as false positives. |
| Qodo | Reviews paused for this account | No review. |

---

## Known Limitations / Follow-ups

- **The threaded build's menus aren't tested in CI.** Only the 7 boot-level tests run on `Web_test`. The full threaded suite runs locally with Docker at 8 or more CPUs (see [CI finding](#ci-finding-threaded-build-on-a-4-cpu-runner)).
- **Full local `Web_test` run (Docker, 16 CPUs): 67/73 passed.** The 3 `test_on_progress_*` failures were a setup mistake (the Docker command didn't copy `custom_shell.html`). The other 3 are an intermittent stall when starting a game on the threaded build (1 of 9 in reruns), tracked in #1364.
- **The PR description still holds the empty template** (CodeRabbit's pre-merge check).
- **#1242:** the build-manifest step already uses env vars (`06b15ba9`), so its rows in #1242 are done, and the other `browser_test.yml` line numbers there have shifted. The manifest test already passes env vars. The shard harness `_run_sharded_tests` still replaces literal `${{ matrix.test_path }}` and `${{ inputs.pw_timeout }}` text, and must set env vars once #1242 lands.
- **Not filed yet:** `test_difficulty_integration` has no `@pytest.mark.timeout(90)`, unlike the other long tests. If it hits the 30 s limit, `--timeout-method=thread` ends the whole shard.
- **For #1193:** run the shell tests on `custom_shell.html` too once the overlay is gone, and update comments that place the overlay in `custom_shell.html` (`test_audio_web_bridge.gd:12`, `test_advanced_settings_lifecycle.gd:97`, `test_key_mapping_settings_base.gd:33`, `gameplay_settings.gd:10`, some `tests/*.py` docstrings).
- **Next in #1184:** #1190, #1191 and #1192 can start after this PR; #1193 waits for all four.

---

## Reviewer's Guide

### File-Level Changes

| Change | Details | Files |
|---|---|---|
| Test page. | <ul><li>Copy of `custom_shell.html` with five `TEST-ONLY` marker pairs.</li></ul> | `test_shell.html` |
| Presets. | <ul><li>New `Web_test` (threads on, `test_shell.html`, `ci`).</li><li>`Web_thread_off` uses `test_shell.html` and `ci`.</li></ul> | `export_presets.cfg` |
| CI workflow. | <ul><li>Both presets built in one run.</li><li>Threaded Boot Check shard.</li><li>Each shard picks its artifact and `EXPORT_DIR`.</li><li>Manifest values via env.</li></ul> | `.github/workflows/browser_test.yml` |
| PR path filter. | <ul><li>`web_shell` filter runs the browser tests on `*.html` and `export_presets.cfg` changes.</li></ul> | `.github/workflows/lint_test_on_pull.yml` |
| Preset and page tests. | <ul><li>Parity, page and feature checks; marker checks; overlay-reference check; deploy guard.</li></ul> | `tests/ci/test_web_test_preset.py` |
| Workflow tests. | <ul><li>Exact server command through `EXPORT_DIR`; both presets built; each shard serves its own build.</li><li>Boot-check files stay boot-level.</li><li>Manifest validation for both exports (CodeRabbit, extended); manifest env check.</li></ul> | `tests/ci/test_browser_test_workflow.py` |
| Path filter tests. | <ul><li>`web_shell` patterns, output, triggers, run/skip paths.</li></ul> | `tests/ci/test_pr_path_filters.py` |
| Shell behavior tests. | <ul><li>11 tests with a stubbed engine (CodeRabbit).</li></ul> | `tests/ci/test_web_test_shell.py` |
| Bot fixes. | <ul><li>`scan_project.py` docstrings and path handling.</li><li>`load_main_menu_test.py` failure message.</li><li>Two test helpers end with `raise`.</li></ul> | `workspace/scan_project.py`, `tests/load_main_menu_test.py`, `tests/ci/test_docstrings_workflow.py`, `tests/ci/test_update_gdscript_docs.py` |
| Docs and ignores. | <ul><li>Preset table in the benchmark guide; Part 4 note; this Part 5 note; `export/web_test/**`.</li></ul> | `files/docs/Performance_Benchmark_Guide.md`, `files/docs/milestones/27.5/Part_4_...md`, `files/docs/milestones/27.5/Part_5_...md`, `.gitignore` |

**Where to start:** `export_presets.cfg` (the `Web_test` block at the end), then diff `test_shell.html` against `custom_shell.html`: only the 10 marker lines and a final newline differ. Then `browser_test.yml` (two-preset build, matrix and Threaded Boot Check), then `lint_test_on_pull.yml` (`web_shell`), and `test_web_test_preset.py`.

### Assessment against linked issues

| Issue | Objective | Addressed | Explanation |
|---|---|---|---|
| <https://github.com/ikostan/SkyLockAssault/issues/1189> | `test_shell.html` and `Web_test` exist; `Web_test` matches `Web` apart from the four settings | ✅ | Key Changes 1 and 2; parity test. |
| <https://github.com/ikostan/SkyLockAssault/issues/1189> | CI Playwright uses `Web_test`; local runs use `Web_thread_off`; both use `test_shell.html` | ⚠️ | Changed by decision: CI runs the full suite on `Web_thread_off` and the boot check on `Web_test` (see [CI finding](#ci-finding-threaded-build-on-a-4-cpu-runner)). Local runs use `Web_thread_off`, and both use `test_shell.html`. |
| <https://github.com/ikostan/SkyLockAssault/issues/1189> | `Web` and `Web_benchmark` unchanged | ✅ | No change to either; page test and deploy guard. |
| <https://github.com/ikostan/SkyLockAssault/issues/1189> | Every row in "Every preset, every flow" passes | ❌ | CI rows pass (#3433). Still by hand: the `Web_thread_off` local runs, the `Web` player check and the itch.io check after merge. The full local `Web_test` run is done (67/73; the stall is #1364). |
| <https://github.com/ikostan/SkyLockAssault/issues/1189> | All pytest, GUT, gdUnit4 and Playwright suites pass, with no test cases dropped | ✅ | No test dropped. Playwright and `tests/ci` pass in CI (#3433). GUT and gdUnit4 were skipped because no GDScript changed. |

---

## Contributors

### Human contribution (@ikostan)

- **Planning**
  - Designed the #1184 epic: separating the test-only overlay and JS bridge from the player build, split into Phase 1 cleanup (#1185–#1188), Phase 2 test-only code (#1189–#1192) and the player-page strip (#1193), in Milestone 27.5.
  - Filed #1189 with the preset table, the confirm-first steps, the implementation plan and the "every preset, every flow" test matrix.
  - Decided the preset strategy: CI tests a threads-on copy of the player build because players need threads for audio, while local runs stay on `Web_thread_off`.
- **Implementation**
  - Opened #1359 and applied and committed every change: the test page, presets, workflow and tests (`4ea04cf`), the deploy guard (`f5310d6`), the benchmark guide (`dfaeeac`), the review fixes (`daa94a1`, `b242f2e`, `133e35d`) and the Part 4 note for #1188 (`bc18f4a`).
- **Review**
  - Went through every bot finding on the PR and decided each outcome:
    - kept `ci` in the test presets and asked for a deploy guard instead;
    - kept the overlay in `custom_shell.html` for #1193;
    - left the Part 4 note as a record of #1188;
    - approved the stricter marker, overlay-reference and server-path checks.
  - Caught the PyCharm errors and warnings in `test_web_test_preset.py` (unresolved `yaml` and `DEPLOY_WORKFLOW_PATH`, `None` arithmetic) and had them fixed, and questioned the size of the restored file's diff before accepting it.
  - Requested CodeRabbit's unit-test generation (`11b42fb`), then had the new tests reviewed and kept them.
  - Answered the bot threads and resolved them.
  - Caught DeepSource's PTC-W0063 and CodeRabbit's new findings (byte-equality, trailing slash, `normpath` with links) and had each fixed before pushing.
- **Testing and CI investigation**
  - Exported `Web_test` and ran the first Playwright run on it locally (5/5 on Windows 11), as #1189 step 3 asks.
  - Spotted the Core Web Flows failures and collected the job logs, the Playwright trace, the failure screenshot and the video from CI.
  - Asked whether CodeRabbit's commit could be the cause, which was checked and ruled out.
  - Asked for the coverage experiment (`d4dc572`) to be pushed, so the theory could be tested in CI.
  - Ran the Docker reproductions on their PC: `Web_test` at 4, 8 and 16 CPUs, and `Web_thread_off` at 4. Those runs found the cause (CPU, not the server or the code), after the coverage theory had been ruled out.
  - Checked each new CI run and shared the logs, which showed the failing runs predated the latest pushes and that Core Web Flows passed again (73/73) after the switch back.
  - Ran the full local `Web_test` suite (Docker, 16 CPUs) and the reruns that found the intermittent game-start stall, filed as #1364.
- **Decisions**
  - Questioned why CI had moved off `Web_thread_off`, which led to re-checking the plan against CI's 4 CPUs.
  - Chose the final setup: the full suite on `Web_thread_off` plus a Threaded Boot Check on `Web_test`.
  - Chose to fix in this PR, not later: the Aikido manifest finding (env vars), the `scan_project.py` path bug, the `web_shell` path filter and the DeepSource findings (PY-D0003, FLK-E501 #1363, PYL-R1710).
  - Rejected applying Aikido's one-click suggestion after checking it would break yamllint and the tests.
- **Security triage**
  - Reviewed every Aikido finding on `main`. Snoozed the ones already planned (#1232, #1235, #1242) with reasons, and marked both test salts as false positives after confirming they aren't the production salt.
  - Approved the new tasks #1360 and #1361 and chose their milestones (41 and 42), and approved the test-harness note on #1242.
- **Coordination**
  - Held the path-filter proposal and the remaining local checks until the PR's review issues were fixed.
  - Flagged that Milestones 42 and later are due to be replanned.
  - Controlled every push, kept the work to one item at a time, and had the task list and the #1189 finding added.

### Bots / AI contributions

- **@claude (Opus 5.5)**
  - **Confirm-first**
    - Confirmed #1185–#1188 were closed, found the one-line change in `custom_shell.html` and the moved `browser_test.yml` lines.
  - **Verification**
    - Ran the affected `tests/ci` suites, black, ruff, mypy, yamllint and markdownlint.
    - Broke the code on purpose to confirm each new test catches its bug.
    - Gave the steps for the local `Web_test` Playwright run.
  - **Review**
    - Answered each Sourcery and DeepSource finding with a fix or a reply.
    - Found that `9e34048` had overwritten `test_web_test_preset.py`, and reviewed CodeRabbit's generated tests.
  - **CI investigation**
    - Read the failing trace and logs.
    - Proposed and pushed the coverage experiment `d4dc572` at @ikostan's request; it ruled out detailed coverage.
    - Wrote the Docker commands, read the results, checked GitHub's runner limits, and proposed the boot-check design.
  - **Implementation**
    - The revert, the workflow and path-filter changes, the bot fixes and their tests, at @ikostan's direction.
  - **Issues**
    - Assessed the Aikido findings against the planned work.
    - Created #1360, #1361 and #1363, added the test-harness note to #1242, and added the finding to #1189.
- **@sourcery-ai**
  - Reviewed `4ea04cf`, `f5310d6` and `9e34048` (8 findings, see Review).
  - Posted the PR summary, the reviewer's guide and the linked-issue check (6 of 10 at `df471ce`).
- **@coderabbitai**
  - Generated the shell tests, the manifest-validation test and the `Web_thread_off` test (`11b42fb`).
  - Reviewed `4ea04cf` and posted the summary; flagged the unfilled PR description (pre-merge check).
  - Reviewed the later commits: 4 minor findings and 1 outside-diff finding, all fixed (see Review).
- **@deepsource-io**
  - Static analysis of `cc77fb3...133e35d`: one docstring finding, fixed in `133e35d`.
  - PY-D0003, FLK-E501, PYL-R1710 and PTC-W0063, all fixed. A "Code Formatters" check timed out on DeepSource's side once.
- **@deepsource-autofix**
  - Black and isort fixes: `6e64859`, `df471ce`, `933503d`, `ca821d7`.
- **@aikido-pr-checks**
  - Flagged the template injection in the build-manifest step, fixed in `06b15ba9`.
- **@github-actions**
  - Release Drafter updated the draft release notes on each push.
