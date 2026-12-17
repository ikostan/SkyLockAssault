<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# Player page without test buttons: remove the test-only parts from custom_shell.html, add a drift check

## PR Summary

**Title:** Remove test overlays from player shell  
**PR:** [#1380](https://github.com/ikostan/SkyLockAssault/pull/1380) (open, head `43c465af`)  
**Branch:** `player-page-without-test-buttons-remove-the-test-only-parts-from-custom_shellhtml-add-a-drift-check` → `main`  
**Author:** @ikostan  
**Resolves:**

- [#1193 – [TASK] Player page without test buttons: remove the test-only parts from custom_shell.html, add a drift check](https://github.com/ikostan/SkyLockAssault/issues/1193)
- [#1381 – [BUG] Loading screen gears are out of sync: their teeth run into each other](https://github.com/ikostan/SkyLockAssault/issues/1381)

**Milestone:** Milestone 27.5: Separate test-only web code from production builds  
**Labels:** `web`, `menu`, `refactoring`

### Purpose

Sub-task 7 of #1184, the last one. Since #1189 the test builds use their own page, `test_shell.html`, and #1190–#1192 stopped the GDScript from touching the test buttons outside test builds. The player page, `custom_shell.html`, still shipped all of the test overlay to players on itch.io: hidden buttons, sliders and checkboxes, their CSS, their click and change handlers, and the `window.godotInitialized` signal for Playwright.

This PR removes those four parts from the player page and adds two CI checks that keep it that way: a drift check (the test page minus its `TEST-ONLY` blocks must equal the player page) and a player-page check (no test elements, callbacks or markers). It also fixes #1381, found while checking the page: the five loading-screen gears turned at different speeds, so their teeth ran into each other.

| Preset | Page | Before | After |
|---|---|---|---|
| `Web` (players) | `custom_shell.html` | Hidden test buttons, sliders and checkboxes; their CSS and handlers; `window.godotInitialized` | None of these; gears in sync |
| `Web_benchmark` | `custom_shell.html` | Same as `Web` | Same as `Web` |
| `Web_test` | `test_shell.html` | Overlay, handlers, `godotInitialized` | No change, except: START, OPTIONS and QUIT handlers check their callback exists; GPU button border rule; gears in sync |
| `Web_thread_off` | `test_shell.html` | Same as `Web_test` | Same as `Web_test` |

---

## Confirm-first results

- **#1189, #1190, #1191 and #1192 are merged** (#1359, #1371/#1373, #1375, #1377).
- **The four test-only parts were re-checked on `main` (`729b896`).** They were still at the lines #1193 gives (CSS `:23-43` and `:59-75`, HTML `:218-265`, JS `:305` and `:366-398`), and each one sits inside a `TEST-ONLY` marker pair in `test_shell.html`.
- **One difference between the pages that #1193 didn't list.** #1192 had guarded the START, OPTIONS and QUIT handlers on the player page only. The test page still called the callbacks directly. Those guards now live in `test_shell.html` (Key Changes 4).
- **GPU warning modal, before and after.** Screenshots with a forced software renderer match apart from the rotating gears, and the dismiss button's computed style is identical (border, background, colour, font, padding, position, size).

---

## Key Changes

### 1. Player page stripped (`custom_shell.html`, `98031ab2`)

- `custom_shell.html` is now exactly `test_shell.html` with every `TEST-ONLY` block removed: no overlay CSS, no buttons, sliders or checkboxes, no click and change handlers, no `window.godotInitialized = true;`.
- Kept: the GPU warning modal, the loading screen, the boot script with its `onProgress` telemetry, and the GPU check.
- `border: none !important;` on `#gpu-warning-dismiss-btn`. The removed overlay rule for every `button` had also set `border: none`; without it the button would get the browser's default border.
- The file now ends with a newline, so the drift check can compare the pages byte for byte.

### 2. CI checks for the player page (`tests/ci/test_player_shell.py`, new, `98031ab2`)

- **Drift check:** `test_shell.html` with its `TEST-ONLY` blocks removed equals `custom_shell.html`. On a mismatch it names the first line that differs. Nested or unmatched markers fail.
- **Player-page check:** no `TEST-ONLY` markers; no overlay element is declared, styled or looked up (the IDs come from the marked overlay in `test_shell.html`, so a new test button is covered automatically); the GPU warning button is the page's only button, input or select; no `window.*Pressed`, `window.change*`, `window.toggle*` or `window.godotInitialized`.
- Every player-facing part is still there (12 snippets: GPU modal, loading screen, canvas, `$GODOT_URL`, `$GODOT_CONFIG`, `onProgress`, `bootEngine()`, `startGame()`, the GPU check).
- Both pages carry the border reset on the GPU warning button.

### 3. Shell tests on both pages (`tests/ci/test_web_test_shell.py`, `98031ab2`)

- The player-facing tests (rejected start, software-renderer warning, GPU probe bypass, `onProgress` percentages) now run on both pages.
- The start test runs on both pages: the test page sets `window.godotInitialized`, the player page never does.
- `test_player_shell_keyboard_activation_of_main_menu_overlays` became `test_test_shell_keyboard_activation_of_main_menu_overlays`: the hidden buttons now exist only on the test page, so the test moved with them. Same three hook states.
- New: `test_player_shell_keyboard_reaches_no_overlay` (Tab and Enter on the player page reach no control and call no hook) and `test_gpu_warning_button_looks_the_same` (computed style of the dismiss button on both pages).

### 4. Test page matched to the player page (`test_shell.html`, `b9610a5b`)

- The same `border: none !important;` on `#gpu-warning-dismiss-btn`.
- START, OPTIONS and QUIT handlers guarded (`window.startPressed && window.startPressed([])`), as #1192 did on the player page.

### 5. Gear sync (#1381, both pages, `6994d925`)

- All five gears have 12 teeth and mesh in a chain, so they must turn at one speed in alternating directions. They had 9.5 s, 16.5 s, 9.5 s, 6 s and 3 s per turn; now all take 6 s.
- Each gear starts at its own angle (g2 +2.5°, g3 −1°, g4 −1°, g5 +4°), so its teeth sit in its neighbour's gaps.

### 6. Gear sync in every supported browser (both pages, `43c465af`)

- `6994d925` animated the separate `rotate` CSS property, which needs Chrome/Edge 104+. The README supports Chrome and Edge 90+ (CodeRabbit).
- The keyframes are plain `transform: rotate()` again, and each start angle is a negative `animation-delay` (start angle ÷ 360° × 6 s).

---

## Design Decisions

- **Generate, don't maintain, the player page.** The player page is defined as "the test page minus its `TEST-ONLY` blocks". The drift check enforces it, so a player-facing change made in only one page fails CI.
- **Guards moved to the test page instead of dropped.** The keyboard test for the hidden START, OPTIONS and QUIT buttons had nowhere to run once the player page lost them. Moving the guards keeps all three hook states tested, and the test page behaves the same whenever the callbacks are registered.
- **Overlay IDs read from the test page.** The player-page check takes the IDs from the marked overlay in `test_shell.html` instead of a hard-coded list.
- **Gear start angles as negative delays, not a static `transform`.** A static `transform` plus an animated `rotate` property was simpler, but it needs Chrome/Edge 104+. With negative delays, plain `transform` keyframes work in every browser the README supports.
- **#1381 in this PR.** The gear CSS sits in the player-facing part of both pages, the part the drift check compares, so the fix goes into both pages together, here.
- **Out of scope (#1193):** the presets' export filters (unchanged) and the Snyk scan of `export/web`. **Out of scope (#1381):** redrawing the gears (they have the same tooth count at different sizes, so a small graze remains) and the loading-screen machine (#1382–#1385).

**Behavior changes to expect:**

- `Web` (players) and `Web_benchmark`: no test buttons, handlers or `window.godotInitialized`; Tab from the game canvas reaches no hidden button; the loading-screen gears turn in step. Everything else players see and do stays the same.
- `Web_test` and `Web_thread_off`: Enter on a hidden START, OPTIONS or QUIT button no longer throws when its callback is missing; the loading-screen gears turn in step.

---

## Verification

| State | Result |
|---|---|
| Local, `tests/ci/test_player_shell.py`, `test_web_test_shell.py`, `test_web_test_preset.py` at `43c465af` (Playwright with Chrome) | 65/65 |
| Local, all of `tests/ci` on the same page content | All pass except two files that need the CI environment (`test_update_gdscript_docs.py` needs `google-genai`; `test_salt_injection.py::test_injection_readonly_file` can't run as root). Neither touches the pages. |
| Local, `splash_transition_flow_test.py` `onProgress` tests against `custom_shell.html` | 3/3: the handler is still found and works |
| GPU warning modal, before vs after (Chrome, forced software renderer) | Screenshots match apart from the rotating gears; the dismiss button's computed style is identical |
| Gears, Chrome, 60 s, 10x render: worst / mean overlap between neighbours | Before 8519 / 3937 px; `6994d925` 204 / 130 px; `43c465af` 178 / 110 px |
| CI at `98031ab2` (first push) | Failed: CI/CD Infrastructure Tests, 4 of 1380 (`test_shell.html` didn't have the border rule or the guards yet). Fixed in `b9610a5b`. |
| CI at `43c465af` (head) | When this note was written: Build Web Artifact, CI & Security, Threaded Boot Check and both CI/CD Infrastructure Tests jobs pass; Core Web Flows was still running. GUT, gdUnit4, GDScript lint and docstring jobs are skipped (no GDScript changes). |

**Breaking the code on purpose** (local copy, undone after the run):

| Change | Fails |
|---|---|
| Remove the border rule from `custom_shell.html` | Drift check, `test_gpu_warning_button_resets_its_border[custom_shell.html]`, `test_gpu_warning_button_looks_the_same[custom_shell]` |
| Put `window.godotInitialized = true;` back into `custom_shell.html` | Drift check, `test_player_shell_has_no_test_callbacks`, `test_success_publishes_readiness_after_start_resolves[custom_shell]` |
| Remove the START guard from `test_shell.html` | `test_test_shell_keyboard_activation_of_main_menu_overlays[absent]` and `[cleared]` |
| Change text in `custom_shell.html` only | Drift check and the 3 software-renderer tests on `custom_shell` |

**Still to run by hand** (#1193 test matrix): `Web_thread_off` headless and headed (`run_browser_tests.sh`), `run_pipeline.sh` and the docker-compose nginx run; the local `Web` export check (GPU warning modal looks the same and its button works, loading screen and progress, menu music on first click, Start, play, pause and resume, Options and every sub-menu with mouse and keyboard, settings persist after a reload, Quit → itch.io, no test buttons in the page source, `window.startPressed` and `window.godotInitialized` are `undefined`, no console errors); the same check on itch.io after the deploy from `main`.

---

## Review

| Reviewer | Finding | Outcome |
|---|---|---|
| CodeRabbit | Major (`custom_shell.html:115`): the border reset was only on the player page, so the drift check and `test_gpu_warning_button_resets_its_border[test_shell.html]` failed | Fixed in `b9610a5b`. Marked addressed by CodeRabbit. Thread resolved. |
| CodeRabbit | Minor (`custom_shell.html:64-65`): the separate `rotate` property needs Chrome/Edge 104+, but the README supports Chrome and Edge 90+; there the gears would stand still | Fixed in `43c465af`. On @ikostan's request CodeRabbit re-checked `43c465a` and confirmed the CSS fixes it (no browser run). Thread left open for @ikostan to resolve. |
| CodeRabbit | Pre-merge check: the description is the empty template (Purpose, "Closes #", Key Changes) | Open: fill it from this note, with `Closes #1193` and `Closes #1381`. |
| DeepSource | Static analysis of `729b896...43c465a` | Grade A. |
| Sourcery | No review: the monthly limit of free reviewed lines was used up | No review. |
| Qodo | Reviews paused for this account | No review. |

---

## Known Limitations / Follow-ups

- **By-hand rows of the #1193 matrix** are still open (see Verification).
- **The PR description is still the empty template.** With a squash merge, only issues named in it are closed, so it needs `Closes #1193` and `Closes #1381`.
- **Comments still place the overlay in `custom_shell.html`:** `test/gut/test_audio_web_bridge.gd:12`, `test/gut/test_audio_settings_lifecycle.gd:512`, `test/gut/test_advanced_settings_lifecycle.gd:98`, `test/gut/test_key_mapping_settings_base.gd:33`, `scripts/ui/menus/gameplay_settings.gd:10`, `tests/navigation_to_audio_test.py:18`, `tests/unmute_from_zero_test.py:21`, `tests/volume_sliders_mutes_test.py:15`. Each should say `test_shell.html`. Not in this PR.
- **The gears still graze slightly** (178 px worst on a 10x render, about 2 px on the page): same tooth count at different sizes. Fixing it means redrawing the gears.
- **The loading-screen machine** (pump, conveyor, carts, oil tear, one generator for both pages) is planned in #1382 (#1383–#1385) and starts after this PR.

---

## Reviewer's Guide

### File-Level Changes

| Change | Details | Files |
|---|---|---|
| Player page stripped. | <ul><li>Four test-only parts removed.</li><li>GPU button border reset; final newline.</li></ul> | `custom_shell.html` |
| Test page matched. | <ul><li>GPU button border reset.</li><li>START, OPTIONS and QUIT guards.</li></ul> | `test_shell.html` |
| Gear sync (#1381). | <ul><li>One 6 s period, alternating directions.</li><li>Start angles as negative delays, `transform` keyframes.</li></ul> | `custom_shell.html`, `test_shell.html` |
| Drift and player-page checks. | <ul><li>Stripped test page equals the player page.</li><li>No markers, overlay IDs, test callbacks; player parts kept; border reset on both.</li></ul> | `tests/ci/test_player_shell.py` |
| Shell tests on both pages. | <ul><li>Player-facing tests parametrized over both pages.</li><li>Keyboard test moved to the test page; 2 new tests.</li></ul> | `tests/ci/test_web_test_shell.py` |

**Where to start:** diff `test_shell.html` against `custom_shell.html`: only the `TEST-ONLY` blocks should differ. Then `test_player_shell.py` (`_strip_test_only()` and the drift check first), then the parametrized tests in `test_web_test_shell.py`. The gear CSS change is 15 lines, identical in both pages.

### Assessment against linked issues

| Issue | Objective | Addressed | Explanation |
|---|---|---|---|
| <https://github.com/ikostan/SkyLockAssault/issues/1193> | `custom_shell.html` has none of the four test-only parts | ✅ | Key Changes 1; enforced by the player-page check. |
| <https://github.com/ikostan/SkyLockAssault/issues/1193> | The drift check and the player-page check pass | ✅ | Key Changes 2; 65/65 locally at the head. |
| <https://github.com/ikostan/SkyLockAssault/issues/1193> | The GPU warning button looks and works the same | ✅ | Screenshots and computed style match; `test_gpu_warning_button_looks_the_same`; software-renderer tests on both pages. |
| <https://github.com/ikostan/SkyLockAssault/issues/1193> | Every row in "Every preset, every flow" passes | ❌ | CI rows pass or are running at the head. The `Web_thread_off` local runs, the `Web` export check and the itch.io check are still by hand. |
| <https://github.com/ikostan/SkyLockAssault/issues/1193> | All pytest, GUT, gdUnit4 and Playwright suites pass, with no test cases dropped | ⏳ | No test case dropped (the keyboard test moved to the test page). GUT and gdUnit4 skipped (no GDScript changes); Core Web Flows still running when this note was written. |
| <https://github.com/ikostan/SkyLockAssault/issues/1381> | The gears turn like a meshed train, teeth between teeth | ✅ | Key Changes 5 and 6; worst overlap 8519 → 178 px (10x render). |

---

## Contributors

### Human contribution (@ikostan)

- **Planning**
  - Designed the #1184 epic and ordered it so this last sub-task started only after #1189–#1192 had moved the tests to their own page and gated the GDScript.
  - Filed #1193 with the confirm-first steps, the four parts with their line numbers, the drift and player-page checks, the out-of-scope list and the full preset test matrix.
- **Decisions**
  - Spotted that the loading-screen gears were out of sync, had #1381 filed in Milestone 27.5 and decided to deliver the fix in this PR.
  - Kept the loading-screen machine out of this PR and had it planned as #1382–#1385.
- **Implementation**
  - Committed the player page, the new checks and the shell tests (`98031ab2`) and opened #1380.
- **Review triage**
  - Triaged CodeRabbit's two findings, asked CodeRabbit to re-check the browser fix, and added the before/after GIF to #1381.
- **Testing and CI**
  - Investigated the failing first CI run (4 tests in `tests/ci`) and passed on the log that pointed to the missing `test_shell.html` changes.
- **Coordination**
  - Kept #1193's scope, approved each push, and controls the merge.

### Bots / AI contributions

- **@claude (Opus 5.5)**
  - Ran the confirm-first checks and wrote the player page change, `test_player_shell.py` and the shell-test updates that @ikostan committed in `98031ab2`.
  - Pushed three commits to this PR:
    - `b9610a5b` (`test_shell.html`): GPU button border reset and the START, OPTIONS and QUIT guards, fixing the 4 CI failures of the first push.
    - `6994d925` (`custom_shell.html`, `test_shell.html`): one 6 s period and start angles for the five gears (#1381).
    - `43c465af` (`custom_shell.html`, `test_shell.html`): `transform` keyframes and negative delays, so the gears turn in Chrome/Edge 90–103 (CodeRabbit's finding).
  - Measured the gear overlap before and after, compared the GPU modal, broke the code on purpose to show each new check catches it, drafted #1381 and wrote this note.
- **@coderabbitai**
  - Reviewed the PR: 1 major (border reset missing on the test page, fixed and marked addressed) and 1 minor (the `rotate` property needs Chrome/Edge 104+, fixed and confirmed on re-check). Flagged the empty description.
- **@deepsource-io**
  - Static analysis of `729b896...43c465a`: grade A.
- **@github-actions**
  - Release Drafter updated the draft release notes on each push.
