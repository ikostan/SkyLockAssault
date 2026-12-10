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

This PR adds that page (`test_shell.html`) and a new CI preset, `Web_test`: a threads-on copy of the player preset `Web`. CI used to test the threads-off build, which players never get. Threads change how this game runs: Stream audio playback mixes on its own thread, the loading and splash screens load scenes on real threads, and `patch_index_js.sh` only patches threaded exports.

| Preset | Threads | HTML page | Feature tag | Used for |
|---|---|---|---|---|
| `Web` | on | `custom_shell.html` | none | Players (itch.io). Unchanged. |
| `Web_test` (new) | on | `test_shell.html` | `ci` | Playwright in CI |
| `Web_thread_off` | off | `test_shell.html` (was `custom_shell.html`) | `ci` (was none) | Local Playwright runs |
| `Web_benchmark` | off | `custom_shell.html` | `benchmark` | Benchmark. Unchanged. |

The PR also carries the milestone note for #1188 (Part 4, added after #1357 merged).

---

## Confirm-first results

- **#1185–#1188 are merged: confirmed** (all four closed).
- **`custom_shell.html` changed since `3aa0228`:** one line. `:387` now guards `window.optionsBackPressed` before calling it. The line count didn't change, so every line number in #1189 still holds; `test_shell.html` copies the current version.
- **`browser_test.yml` line numbers moved:** the "Refactor Suite" shard was removed (#1194). The real lines are 59, 69, 73, 78, 83, 87, 98, 130, 134, 204, 303, 304, 319 and 384 (the issue listed 134, 138, 208, 307, 308, 323, 388 for the last seven).
- **Issue text corrections:** the server check is at `test_browser_test_workflow.py:64`, not `:63`. The CSS part covers two ranges, so the four test-only parts need five marker pairs.
- **First Playwright run on `Web_test` locally (step 3): passed.** `audio_flow`, `back_flow` (2 tests), `difficulty_flow` and `difficulty_integration`, 5/5 in 42.9 s on Windows 11 (Python 3.14.6, Playwright 0.9.0 plugin), served by `serve_web_export.py`. In CI the same tests fail (see [CI status](#ci-status-open)).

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

### 3. CI workflow (`.github/workflows/browser_test.yml`)

- All 14 `Web_thread_off` / `export/web_thread_off` references → `Web_test` / `export/web_test`: export, flatten, `patch_index_js.sh`, build manifest, artifact upload and download, server, V8-to-LCOV conversion and the Codecov upload directory.
- The `inject_ci_flag.py` step stays.
- The local tools stay on `Web_thread_off`: `run_browser_tests.sh`, `run_pipeline.sh`, `infra/docker-compose.yml` and the default export directory in `serve_web_export.py`.

### 4. Other files

- `.gitignore`: `export/web_test/**`.
- `files/docs/Performance_Benchmark_Guide.md`: the Step 4 paragraph no longer says `Web_thread_off` is unchanged, and lists all four web presets in a table.
- `files/docs/milestones/27.5/Part_4_...md`: the milestone note for #1188 (`bc18f4a`).

### 5. Tests (`tests/ci`)

**No test case was removed.** 34 new tests; `test_browser_test_workflow.py` went from 27 to 31.

- **`tests/ci/test_web_test_preset.py` (new): 19 tests.**
  - `Web_test` matches `Web` in every setting except the four allowed ones; it keeps threads on and its own export path.
  - `Web_test` and `Web_thread_off` use `res://test_shell.html` and `ci`; `Web` and `Web_benchmark` use `res://custom_shell.html`; `Web` never has `ci`.
  - `Web_thread_off` keeps threads off and `export/web_thread_off/index.html` (from @coderabbitai, `11b42fb`).
  - `export/web_test/**` is gitignored.
  - Markers: paired and not nested, alone on their line, `<!-- -->` in HTML and `/* */` inside `<style>`/`<script>`; each of the four parts is inside a pair; the GPU warning, loading screen and boot code are outside every pair.
  - `test_every_reference_to_an_overlay_element_is_inside_markers`: collects the 40 IDs declared in the marked HTML and fails on any line outside the markers that names one (`id=`, `getElementById(...)`, `#id` CSS).
  - `test_itch_deploy_exports_only_the_salted_player_preset`: `deploy_to_itch.yml` exports only `Web`, runs `inject_salt.sh` before the export, never names a test or benchmark preset and never runs `inject_ci_flag.py`.
- **`tests/ci/test_browser_test_workflow.py`: 27 → 31 tests.**
  - Rewritten, not dropped: the server check (`:64`) now splits the command with `shlex` and asserts the exact argument list, so the directory must be exactly `export/web_test`.
  - New: `test_ci_builds_and_serves_the_threaded_web_test_preset` (the build exports `Web_test` to `./export/web_test`; no `web_thread_off` left in the workflow).
  - New from @coderabbitai (`11b42fb`): `test_web_test_manifest_is_used_to_validate_the_artifact`, 3 cases. It runs the real manifest and validation steps: a current manifest passes, a wrong commit fails, and an old `web_thread_off` manifest doesn't count.
- **`tests/ci/test_web_test_shell.py` (new, from @coderabbitai, `11b42fb`): 11 tests.** It loads `test_shell.html` in Chromium with a stubbed Godot engine, so it needs no game build and no server. It covers:
  - the ready flag appears only after the engine starts;
  - a failed start shows the refresh alert;
  - the GPU warning holds the start until dismissed (click, Enter, Space; Escape doesn't dismiss) and can't start the game twice;
  - a missing GPU context or a failed GPU probe doesn't block the start;
  - progress percentages are valid and capped at 100%;
  - the overlay controls pass numbers, indexes and true/false values;
  - the guarded handlers don't throw before Godot registers them.
- **Experiment, `d4dc572`** (still on the branch): every `Profiler.startPreciseCoverage` call in 11 Playwright test files and `tests/test_utils.py` switched from `"detailed": True` to `"detailed": False`. It didn't fix CI (see [CI status](#ci-status-open)), so it should be reverted before merge.

---

## Design Decisions

- **CI tests a threads-on copy of `Web`, not `Web` itself.** `Web_test` differs only in the page, the `ci` tag and the export path, and a test fails if any other setting drifts. Exporting `Web` with `ci` added would risk shipping a test build.
- **Local runs stay on `Web_thread_off`,** as #1189 decided, so local tools, docker-compose and headed runs don't change.
- **`ci` is saved in both test presets, not only injected.** `inject_ci_flag.py` adds it in CI and in the local scripts anyway; saving it also covers exports made from the editor. @sourcery-ai flagged that `ci` skips the missing-salt guard in `Globals._get_encryption_key()`. That only matters if a test build is shipped, so the PR adds a test that the itch.io deploy exports only `Web`, with the real salt and without `ci`.
- **Markers on their own lines,** so #1193 can strip whole lines and compare the result with `custom_shell.html`.
- **The overlay-reference test derives its ID list from the marked HTML,** so a new test button is covered without editing the test.
- **Out of scope (#1189):** removing the overlay from `custom_shell.html` and the drift check (#1193); guarding the test-only GDScript behind `ci` (#1190–#1192); matching `Web_benchmark` to the player build; fixing game bugs that the threaded run finds (separate issues).

**Behavior changes to expect:**

- None for players: the `Web` preset and `custom_shell.html` are unchanged.
- CI runs Playwright on the threaded build. The Playwright coverage paths in Codecov change from `export/web_thread_off/*.js` to `export/web_test/*.js`, and the threaded `index.js` is a different file, so Playwright coverage jumps once.

---

## Verification

| State | Result |
|---|---|
| Local, `tests/ci` (affected files) | 171 passed: `test_web_test_preset`, `test_browser_test_workflow`, `test_docker_compose_config`, `test_ci_flag_injection`, `test_web_asset_delivery`, `test_nginx_config`, `test_playwright_diagnostics`, `test_pr_path_filters` |
| Local, branch at `ca821d7` | `test_web_test_preset` 19/19, `test_browser_test_workflow` 31/31, `test_web_test_shell` 11/11 |
| Local, Playwright on `Web_test` (Windows 11) | 5/5 passed in 42.9 s (`audio_flow`, `back_flow` ×2, `difficulty_flow`, `difficulty_integration`) |
| Lint | black, ruff and mypy pass on the new test files; yamllint passes on `browser_test.yml`; markdownlint passes on the benchmark guide |
| CI, all PR commits | Build Web Artifact, CI & Security shard, CI Injection Tests, Markdown Lint, YAML Lint: pass |
| CI, Core Web Flows shard | **Fails** on every run that finished it: `6e64859`, `df471ce`, `933503d`, `133e35d`, `d4dc572` (see below) |
| Benchmark | Skipped: the job waits for the browser tests, which fail |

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

### CI status (open)

- **What fails:** in the Core Web Flows shard, `test_audio_flow` and `test_back_flow` time out on `wait_for_function` (10 s). The next test then hits pytest's 30 s limit, and `--timeout-method=thread` ends the whole run, so most of the 73 tests never run.
- **What the trace shows** (`test_audio_flow`, run `48635006337`):
  - Godot starts fine in 2.8 s ("multi-threaded").
  - The page then slows to about 5 frames per second.
  - `window.optionsPressed` never appears, the canvas stays black, and no game log follows "Godot engine started successfully!".
- **Ruled out:**
  - Detailed V8 coverage: the experiment `d4dc572` (function-level coverage) still fails, and `test_back_restores_options_overlays`, which uses no coverage, timed out too.
  - CodeRabbit's tests: Core failed before `11b42fb`, and those tests run in the CI & Security shard.
- **Still open:** the threaded build doesn't reach the main menu on the GitHub runner (Linux, about 4 vCPUs, SwiftShader), but works on a fast Windows PC. Under #1189 ("if tests fail on the threaded build, stop and report"), this needs a decision before merge; any game bug found gets its own issue.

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
| Sourcery | Linked-issue check at `df471ce`: 6 of 10 met, 4 to check by hand | The 4 by-hand items are the Playwright, benchmark and manual runs; Core Web Flows is still failing. |
| CodeRabbit | Generated unit tests (`11b42fb`): shell tests, manifest test, `Web_thread_off` test | All kept: reviewed, and they pass. |
| CodeRabbit | Pre-merge check: Description check failed | Open: the PR description still holds the empty template. It can be filled in from this note. |
| DeepSource | Static analysis of `cc77fb3...133e35d`: docstring missing for `record_transfer` | Fixed in `133e35d`. |
| DeepSource | Autofix (Black and isort) | Applied by the bot: `6e64859`, `df471ce`, `933503d`, `ca821d7`. |
| Aikido | PR check (code) | Passed; Deep Review skipped. |
| Aikido | Repository scan of `main`, reviewed during this PR (not caused by it) | Template injection: snoozed, tracked in #1232 and #1242. Unpinned `snyk/actions/setup@master`: snoozed, tracked in #1235. Docstring bot permissions: new issue #1360. Unverified GUT and gdUnit4 downloads: new issue #1361. Test salts in `workspace/test_injection.sh` and `tests/ci/test_salt_injection.py`: ignored as false positives. |
| Qodo | Reviews paused for this account | No review. |

---

## Known Limitations / Follow-ups

- **Blocking: the Core Web Flows shard fails on `Web_test` in CI** (see [CI status](#ci-status-open)).
- **Revert the experiment `d4dc572`** before merge (and DeepSource's follow-up reformat `ca821d7` of `tests/telemetry_and_hold_test.py`), unless function-level coverage is kept on purpose.
- **The PR description still holds the empty template** (CodeRabbit's pre-merge check).
- **Browser tests don't run when only `*.html` or `export_presets.cfg` change.** The `browser_tests` filter in `lint_test_on_pull.yml` doesn't match them, so a PR like #1193 would skip Playwright. Proposed filter `web_shell: ['*.html', 'export_presets.cfg']`; not decided yet.
- **#1242 note added:** the shard tests in `test_browser_test_workflow.py` replace literal `${{ }}` text and must set environment variables after #1242. `test_web_test_manifest_is_used_to_validate_the_artifact` works the same way and isn't listed in #1242 yet.
- **For #1193:** run the shell tests on `custom_shell.html` too once the overlay is gone, and update comments that place the overlay in `custom_shell.html` (`test_audio_web_bridge.gd:12`, `test_advanced_settings_lifecycle.gd:97`, `test_key_mapping_settings_base.gd:33`, `gameplay_settings.gd:10`, some `tests/*.py` docstrings).
- **Next in #1184:** #1190, #1191 and #1192 can start after this PR; #1193 waits for all four.

---

## Reviewer's Guide

### File-Level Changes

| Change | Details | Files |
|---|---|---|
| Test page. | <ul><li>Copy of `custom_shell.html` with five `TEST-ONLY` marker pairs.</li></ul> | `test_shell.html` |
| Presets. | <ul><li>New `Web_test` (threads on, `test_shell.html`, `ci`).</li><li>`Web_thread_off` uses `test_shell.html` and `ci`.</li></ul> | `export_presets.cfg` |
| CI workflow. | <ul><li>14 paths and preset names → `Web_test` / `export/web_test`.</li></ul> | `.github/workflows/browser_test.yml` |
| Preset and page tests. | <ul><li>Parity, page and feature checks; marker checks; overlay-reference check; deploy guard.</li></ul> | `tests/ci/test_web_test_preset.py` |
| Workflow tests. | <ul><li>Exact server path; `Web_test` build guard; manifest validation (CodeRabbit).</li></ul> | `tests/ci/test_browser_test_workflow.py` |
| Shell behavior tests. | <ul><li>11 tests with a stubbed engine (CodeRabbit).</li></ul> | `tests/ci/test_web_test_shell.py` |
| Docs and ignores. | <ul><li>Preset table in the benchmark guide; Part 4 note; `export/web_test/**`.</li></ul> | `files/docs/Performance_Benchmark_Guide.md`, `files/docs/milestones/27.5/Part_4_...md`, `.gitignore` |
| Experiment (revert). | <ul><li>`"detailed": False` in 20 coverage calls.</li></ul> | 11 `tests/*_test.py` files, `tests/test_utils.py` |

**Where to start:** `export_presets.cfg` (the `Web_test` block at the end), then diff `test_shell.html` against `custom_shell.html`: only the 10 marker lines differ. Then `browser_test.yml` (path renames only) and `test_web_test_preset.py`.

### Assessment against linked issues

| Issue | Objective | Addressed | Explanation |
|---|---|---|---|
| <https://github.com/ikostan/SkyLockAssault/issues/1189> | `test_shell.html` and `Web_test` exist; `Web_test` matches `Web` apart from the four settings | ✅ | Key Changes 1 and 2; parity test. |
| <https://github.com/ikostan/SkyLockAssault/issues/1189> | CI Playwright uses `Web_test`; local runs use `Web_thread_off`; both use `test_shell.html` | ✅ | Key Changes 2 and 3; preset and workflow tests. |
| <https://github.com/ikostan/SkyLockAssault/issues/1189> | `Web` and `Web_benchmark` unchanged | ✅ | No change to either; page test and deploy guard. |
| <https://github.com/ikostan/SkyLockAssault/issues/1189> | Every row in "Every preset, every flow" passes | ❌ | CI Playwright on `Web_test` fails; the `Web_thread_off` local runs, the `Web` player check and the itch.io check are still to do. |
| <https://github.com/ikostan/SkyLockAssault/issues/1189> | All pytest, GUT, gdUnit4 and Playwright suites pass, with no test cases dropped | ❌ | No test dropped and `tests/ci` passes; Core Web Flows fails in CI. |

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
- **Testing and CI investigation**
  - Exported `Web_test` and ran the first Playwright run on it locally (5/5 on Windows 11), as #1189 step 3 asks.
  - Spotted the Core Web Flows failures and collected the job logs, the Playwright trace, the failure screenshot and the video from CI.
  - Asked whether CodeRabbit's commit could be the cause, which was checked and ruled out.
  - Asked for the coverage experiment (`d4dc572`) to be pushed, so the theory could be tested in CI.
- **Security triage**
  - Reviewed every Aikido finding on `main`. Snoozed the ones already planned (#1232, #1235, #1242) with reasons, and marked both test salts as false positives after confirming they aren't the production salt.
  - Approved the new tasks #1360 and #1361 and chose their milestones (41 and 42), and approved the test-harness note on #1242.
- **Coordination**
  - Held the path-filter proposal and the remaining local checks until the PR's review issues were fixed.
  - Flagged that Milestones 42 and later are due to be replanned.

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
  - **Issues**
    - Assessed the Aikido findings against the planned work.
    - Created #1360 and #1361, and added the test-harness note to #1242.
- **@sourcery-ai**
  - Reviewed `4ea04cf`, `f5310d6` and `9e34048` (8 findings, see Review).
  - Posted the PR summary, the reviewer's guide and the linked-issue check (6 of 10 at `df471ce`).
- **@coderabbitai**
  - Generated the shell tests, the manifest-validation test and the `Web_thread_off` test (`11b42fb`).
  - Reviewed `4ea04cf` and posted the summary; flagged the unfilled PR description (pre-merge check).
- **@deepsource-io**
  - Static analysis of `cc77fb3...133e35d`: one docstring finding, fixed in `133e35d`.
- **@deepsource-autofix**
  - Black and isort fixes: `6e64859`, `df471ce`, `933503d`, `ca821d7`.
- **@github-actions**
  - Release Drafter updated the draft release notes on each push.
