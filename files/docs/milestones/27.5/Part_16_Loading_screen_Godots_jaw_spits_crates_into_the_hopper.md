<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# Loading screen: Godot's jaw spits crates into the hopper

## PR Summary

**Title:** Loading screen godots jaw spits crates into the hopper  
**PR:** [#1467](https://github.com/ikostan/SkyLockAssault/pull/1467)  
**Branch:** `loading-screen-godots-jaw-spits-crates-into-the-hopper` → `main`  
**Author:** @ikostan  
**Resolves:**

- [#1386 – [TASK] Loading screen: Godot's jaw spits crates into the hopper](https://github.com/ikostan/SkyLockAssault/issues/1386)

**Also linked:** [#1382 – [EPIC] Loading screen: a working machine driven by the Godot gears](https://github.com/ikostan/SkyLockAssault/issues/1382) (merging closes it too; see Known Limitations)

**Also carries** (merged into this branch, not part of #1386; Key Changes 9):

- [#1465 – Bump release-drafter/release-drafter from 7.11.0 to 8.0.0](https://github.com/ikostan/SkyLockAssault/pull/1465), and the config fix it needs (`60161a1`)
- [#1466 – Bump peter-evans/create-pull-request from 8.1.3 to 8.1.4](https://github.com/ikostan/SkyLockAssault/pull/1466)

**Milestone:** Milestone 27.5: Separate test-only web code from production builds  
**Labels:** `web`

### Purpose

Sub-task 6 of the #1382 epic. After #1392 crates came out of the hopper, but nothing filled it.

This PR makes Godot feed the machine, through the generator. Once per gear turn (every 6 s) the logo's lower jaw drops open and three crates fly out of the mouth, one after another, past the side of the face and into the top of the hopper. Three crates go in per 6 s and one comes out every 2 s, so the hopper's count balances. The spit is timed around the oil tear (#1385): the jaw never moves while the tear is on it.

The branch also carries two Dependabot bumps. Release Drafter 8 needed a one-line config fix, without which the release job, and the `deploy-itch` job behind it, would have failed on `main`.

| Preset | Page | Before | After |
|---|---|---|---|
| `Web` (players) | `custom_shell.html` | Crates come out of a hopper that nothing fills; the logo doesn't move | Every 6 s the logo's jaw opens and three crates fly into the hopper |
| `Web_benchmark` | `custom_shell.html` | Same as `Web` | Same as `Web` |
| `Web_test` | `test_shell.html` | Same as `Web` | Same as `Web`: the generated blocks are identical in both pages |
| `Web_thread_off` | `test_shell.html` | Same as `Web_test` | Same as `Web_test` |

---

## Key Changes

### 1. The jaw (`loading_machine/spit.py`, `jaw_svg()`)

- The logo's lower jaw is its own path. The generator writes it back between a fourth marker pair, `<!-- LOADING-MACHINE:JAW:START -->` … `END`, with `class="godot-jaw"` added and its `d` unchanged. Nothing else in the logo changes.
- It drops 20 logo units (about 21 px): opens at 0.95–1.08 s (ease-out), stays open until 1.7 s and is shut by 1.85 s, on a 6 s cycle.

### 2. The spat crates (`flight_at()`, `spit_css()`, `spit()`)

- Three crates leave the mouth's centre, (−232, −440) in the gears `<svg>`'s units, at 1.02, 1.22 and 1.42 s, a quarter of their size. Each one is full size after 0.1 s, turns once and lands in the hopper 0.93 s after leaving.
- Each crate is three nested groups, all moved with `transform` only: `spat-across` (sideways, steady speed), `spat-rise` (up slowing down, then down speeding up) and `spat-tumble` (turn and size).
- A crate's cycle starts as it leaves the mouth and ends behind the hopper's front, where it waits, out of sight, for the next spit. Negative `animation-delay`s put every crate in the hopper when the page opens.
- A 4-unit `#3d3d3d` outline, like the oil drop's, shows a crate against the black face.
- `crates_per_spit()` works out the number of crates from the spit interval and the gate's (`CRATE_TURN`), so what goes in always matches what comes out.

### 3. The generator refuses a broken spit (`check_timing()`, `check_path()`)

Before anything is written:

- the spits divide the 12 s scene, and the gate drops a whole number of crates per spit;
- every crate leaves while the jaw is open and lands before the next spit;
- the jaw doesn't move while the tear is on it (`TEAR_ON_JAW`, 2.0–3.15 s);
- every 5 ms of its flight, a crate passes below the logo's "Game engine" and goes in through the hopper's top, not its side;
- it ends fully behind the hopper's front, outline included;
- `SPIT_EVERY` and `CRATE_TURN` are above 0, and a flight isn't too short to check (`9a59c24`), so a broken setting is a clean refusal, not a crash.

### 4. Generator (`build_loading_machine.py`)

- The `jaw` marker pair and block; the spit's CSS in `build_css()`; the crates in `build_parts()`.
- Layer order: the spat crates are drawn over the logo, the gears, the carts and the tunnels, and behind the hopper's front, the conveyor and the tear.

### 5. Guide (`files/docs/Loading_Screen_Machine.md`)

The jaw and the spat crates, the fourth marker pair, `spit.py` and its rules, the two test files, and which points to measure again if either `<svg>` changes size.

### 6. Generator tests (`tests/ci/test_loading_machine_spit.py`, 18 tests, 43 runs)

They read the written pages, not the generator's constants, except where a test changes the spit's settings.

- **Pages:** `--check` passes and both pages carry the same jaw; without the markers and the class, the logo is byte for byte the one from before (SHA-256); a changed jaw alone fails `--check` and is repaired by a run.
- **Clock:** stops run from 0% to 100% and only `transform` is animated; crates in = crates out over 12 s; the jaw's opening and shutting times; the jaw is still while the tear is on it.
- **Crates:** leave small and 0.2 s apart; fly one smooth arc and turn once; go in through the hopper's top; stay hidden until the next spit, also without animations; have the outline and the right layer; the path and size the generator checks are the ones the page draws.
- **Refused settings:** 16 broken settings, a landing without room for the outline, and nothing written when a rule is broken.

### 7. Browser tests (`tests/ci/test_loading_screen_spit_browser.py`, 6 tests, 12 runs on both pages)

Real DOM, stubbed engine, 1280 × 720, animations paused at set times.

- `test_the_jaw_opens_once_per_gear_turn`: open at 1.3 s, shut at 0.5 s and 2.5 s, and the same 6 s later.
- `test_a_crate_flies_from_the_mouth_into_the_hopper`: near the mouth at 1.05 s, between the head and the hopper at 1.5 s, hidden from 2.0 s.
- `test_all_three_crates_wait_in_the_hopper_between_spits`, `test_the_hoppers_front_covers_a_landed_crate`.
- `test_crates_pass_clear_of_the_tear_and_the_logos_text`: every 0.02 s of a spit.
- `test_the_tear_is_never_on_the_jaw_while_it_moves`: every 0.02 s of the 12 s loop.

### 8. Existing tests

- `conftest.py`: the `spit_part` fixture. `test_loading_machine_railway.py`: the layer test expects `spit-crates` before the hopper. `test_loading_machine.py`: docstring only. No test case removed.

### 9. Also in this PR, not part of #1386

| Commit | What | Files |
|---|---|---|
| `001d927` (#1465) | Release Drafter 7.11.0 → 8.0.0 | `.github/workflows/release_drafter.yml`, `release_drafter_pr.yml` |
| `60161a1` | v8 removed `$TITLE`, `$NUMBER` and `$AUTHOR` from change templates, so its job failed. `change-template` now uses `$CHANGE_TITLE`, `$CHANGE_REFERENCE` (which already has the `#`) and `$CHANGE_AUTHOR` | `.github/release-drafter.yml` |
| `fe93205` (#1466) | create-pull-request 8.1.3 → 8.1.4, used by the docstring bot | `.github/workflows/bi_weekly_gd_docstrings.yml` |
| `8b2125c` (part) | Two tests: the release note line's format, and both Release Drafter workflows on the same revision and config | `tests/ci/test_release_drafter_workflow.py` |

---

## Design Decisions

- **One spit per gear turn.** Every 2 s and every 4 s were tried for #1386 and felt too busy.
- **An almost flat arc.** A crate rises 12 units, about 3 px. The way out is narrow: the tear hangs above the crates' path under the eye, and "Game engine" starts right of the face. A higher arc touches one or the other.
- **The landing is 10 units right of the hopper's middle**, so a crate clears the hopper's left edge on its way in.
- **Three nested groups, not the two in #1386.** Two groups make the arc; the third keeps the turn and the growth off the arc's easing.
- **Hidden by position, not by `opacity`.** The hopper's front covers a waiting crate, so only `transform` is animated and the jump back to the mouth is never seen.
- **The jaw is the logo's own path, not a copy drawn over it**, so the logo can't show two jaws or drift from the original.
- **The tear's time on the jaw was measured, not taken from #1386.** On the real page it is 2.03–3.12 s, not 2.25–2.9 s. The jaw shuts at 1.85 s, so #1386's jaw timing still holds.
- **Release Drafter: fix the config, not go back to v7.** It is one line, and going back would only postpone it.
- **Out of scope:** the conveyor (#1384), the carts (#1390), the hopper, gate and crates (#1392), the tear (#1385) and any other change to the logo.

**Behavior changes to expect:**

- All four presets: while the WASM loads, Godot's jaw opens every 6 s and three crates fly into the hopper.
- The rest of the scene, the GPU warning modal, the loading progress and the hand-off to the game are unchanged. No JavaScript added.
- Release notes keep their format: `* Title (#1467) @ikostan`.

---

## Verification

| State | Result |
|---|---|
| Local (Python 3.13, Chromium) on `9a59c24`: all loading-machine, loading-screen, drift, player-page, test-page and Release Drafter tests | 291/291 |
| Local, `build_loading_machine.py --check` on `9a59c24` | Exit 0: both pages up to date |
| Local, `tests/ci` collected against `main` | No test case removed; 57 added |
| Local, Black on `.github/scripts` and `tests/ci`; pylint on the spit module and its tests | Clean (pylint 10.00/10) |
| Local, markdownlint on the guide | 0 issues |
| File sizes | Largest file in the PR 608 lines (`test_shell.html`); `spit.py` 338 |
| Rendered frames (Chromium, animations paused, 1280 × 720) | The jaw opens, crates pass under the tear and the text and drop into the hopper. The mouth's gap at its middle grows from 11 to 33 px on both pages |
| CI, Release Drafter PR Updates | Failed on the first run (#6783, v8 with the old template); passes since `60161a1` (#6784–#6789) |
| CI, Pull Request Pipeline on `1868c52` ([#3548](https://github.com/ikostan/SkyLockAssault/actions/runs/50943701129)) | Success, 17 min 19 s. Passed: Markdown Lint, YAML Lint, CI/CD Infrastructure Tests (2 jobs), Browser Functional Tests (build and 3 shards) |
| CI, same run, skipped by the path filter (no GDScript, scene or benchmark change) | GDScript Docstring Contract, GDScript Lint and Format Check, GDUnit4, GUT, Performance Benchmark |
| CI, Pull Request Pipeline on `8b2125c` ([#3549](https://github.com/ikostan/SkyLockAssault/actions/runs/50950570444)) | Success, 19 min 7 s |
| CI, Pull Request Pipeline on `85d6bf0` ([#3550](https://github.com/ikostan/SkyLockAssault/actions/runs/50955871581)) | At 02:49 UTC, 2026-12-22: running, only the Core Web Flows browser shard left; the other jobs pass |
| CI, Pull Request Pipeline on `9a59c24`, the last code commit ([#3551](https://github.com/ikostan/SkyLockAssault/actions/runs/50956644574)) | Waiting for #3550 to finish at 02:49 UTC |
| CI, earlier pipeline runs (#3545–#3547) | Cancelled |
| DeepSource (Python, JavaScript) on `85d6bf0` | Pass |

**Breaking the code on purpose** (local copies at `1868c52` and `8b2125c`, undone after each run):

| Change | Fails |
|---|---|
| Jaw drops 10 units, not 20 | `test_the_jaw_drops_20_units_and_shuts_on_time`, and on both pages `test_the_jaw_opens_once_per_gear_turn` |
| Jaw shuts at 2.3 s | The generator refuses ("the jaw moves while the tear is on it") |
| Crates 0.1 s apart | `test_crates_leave_the_mouth_small_0_2_s_apart` |
| Arc rises 30 units | The generator refuses ("a crate crosses the logo's text") |
| Crates drawn over the hopper | `test_spat_crates_are_outlined_and_fly_behind_the_hoppers_front`, and on both pages `test_the_hoppers_front_covers_a_landed_crate` |
| Positive `animation-delay`s | `test_crates_leave_the_mouth_small_0_2_s_apart` |
| Easing on the page differs from the checked path | `test_flight_model_matches_the_written_animation`, `test_a_crate_goes_in_through_the_hoppers_top` |
| Crate size wrong in the checked path | `test_flight_model_matches_the_written_animation` (since `85d6bf0`; its first tolerance let this through) |
| Outline left out of the checks | `test_landing_requires_room_for_the_outline` |
| Tear checked against the first spit only | `test_spit_rejects_broken_settings` (`second-spit-under-the-tear`) |
| One Release Drafter workflow back on v7 | `test_both_draft_workflows_use_the_same_action_revision_and_config` |
| Old variable in the change template | `test_release_note_has_title_reference_and_author` |

**Still to run by hand** (#1386's test matrix): the `Web` export in Chrome, Firefox and Safari, plus an older Chrome or Edge (90–103) if there is one: the jaw opens once per gear turn, three crates fly into the hopper, the tear and the spit don't clash, no console errors. Then the itch.io page after the deploy from `main`.

---

## Review

- **@qodo-code-review**: 4 findings.
  - High, `.github/workflows/release_drafter.yml`: Release Drafter 8 rejects the old change template, which blocks the itch.io deploy. Fixed in `60161a1`; resolved.
  - Low, `spit.py`: the hopper lip's size is in two places, `LIP = 6.0` here and a bare `6` in `hopper()` in `crates.py`. Valid: if the lip changes, the side check uses the old size. **Open.**
  - Low, `spit.py` (on `9a59c24`): a flight of 2.5–7.5 ms is checked at 1 or 2 points only, more than 5 ms apart. Valid, but far from the real flight of 930 ms, which is checked every 5 ms. **Open.**
  - Low, this note: Godot's logo usage guidelines and the check by hand aren't done yet. Right; both are in Known Limitations.
- **@deepsource-io**: 2 inline findings in `test_loading_machine_spit.py`, both missing docstrings on nested helpers. Fixed by @copilot in `c0d00fa` and `1868c52`; resolved.
- **@sourcery-ai**: skipped the first push (monthly line limit), then checked the linked issues and reviewed the PR at `8b2125c`: 3 findings, all resolved.
  - Medium, `custom_shell.html`: "Jaw never opens visibly", because the face would still be drawn under the jaw. **Not valid:** the jaw is a separate path with nothing drawn behind the gap; the gap grows from 11 to 33 px (Verification).
  - Medium, `spit.py`: `SPIT_EVERY` or `CRATE_TURN` at 0, or `FLIGHT` under 0.0025 s, ends in a `ZeroDivisionError` traceback, not a clean refusal. Valid, but only reachable by editing the constants. Fixed in `9a59c24`: both checks refuse such settings, with a test case for each.
  - Low (medium in its earlier check): #1386's milestone note is missing. Fixed by this note (`85d6bf0`).
  - #1386 at `8b2125c`: 9 of 13 requirements met; the rest are this note, the CI results, the browser check and the logo guidelines.
- **@coderabbitai**: reviewed up to `60161a1`: no code findings; merge risk moderate (workflow action upgrades).
  - Its description check failed on the unedited template; the description has since been filled in and the check no longer fails. It still notes the missing Checklist and Contributors sections.
  - Linter notes in its review (Ruff `zip()` without `strict=`, ast-grep regex and XML warnings): no change. The tests parse only the generator's own output.
  - Wrote 14 more test runs on request (`8b2125c`). Reviewed by @claude: all kept; one tolerance was too loose for a crate's size, tightened in `85d6bf0`.
  - Then reviewed up to `85d6bf0`: no code findings, but its scope check failed: the Release Drafter fix, the action bumps and their test don't belong to #1386, and it suggests a separate PR. They are listed apart in Key Changes 9.
  - Linter notes on `test_release_drafter_workflow.py` (`yaml.load()` with `BaseLoader`): not a risk; `BaseLoader` builds only plain text, lists and mappings, and the files are the repo's own.

---

## Known Limitations / Follow-ups

- **Godot's logo usage guidelines aren't checked yet.** #1386 asks for this before shipping, as the PR animates part of the logo. The logo is CC BY 4.0, which allows changes with credit.
- **Merging closes the epic.** #1382 is linked to this PR next to #1386. If anything in the epic is still open, unlink it before the merge.
- **Two small open findings in `spit.py`** (both Qodo): the lip size in two places, and the check of flights under 7.5 ms. Neither affects the pages.
- **Mixed scope.** The branch also carries the Release Drafter and docstring bot bumps (Key Changes 9).
- **Checked in Chromium only.** Firefox and Safari are part of the check by hand.
- **No benchmark for this PR.** The path filter skips it, and it measures the game after `#loading` is hidden, so the loading machine isn't in it.
- **The mouth, the text's edge and the tear's time on the jaw are measured values.** If either `<svg>` changes size, measure them again (in the guide).

---

## Reviewer's Guide

### File-Level Changes

| Change | Details | Files |
|---|---|---|
| Jaw and spat crates. | <ul><li>Settings; `crates_per_spit()`, `flight_at()`, `flight_corners()`; checks (`check_timing()`, `check_path()`); CSS and SVG (`jaw_svg()`, `spit_css()`, `spit()`).</li></ul> | `.github/scripts/loading_machine/spit.py` |
| Generator. | <ul><li>Fourth marker pair; the spit's CSS and SVG in the layer order above.</li></ul> | `.github/scripts/build_loading_machine.py` |
| Generated blocks. | <ul><li>The jaw's markers, added once by hand; new CSS and SVG, identical in both pages.</li></ul> | `custom_shell.html`, `test_shell.html` |
| Guide. | <ul><li>The jaw and the spat crates, their rules, module and tests.</li></ul> | `files/docs/Loading_Screen_Machine.md` |
| Generator tests. | <ul><li>18 tests (43 runs); `spit_part` fixture; the layer test expects the new layer.</li></ul> | `tests/ci/test_loading_machine_spit.py`, `tests/ci/conftest.py`, `tests/ci/test_loading_machine_railway.py`, `tests/ci/test_loading_machine.py` |
| Browser tests. | <ul><li>6 tests on both pages.</li></ul> | `tests/ci/test_loading_screen_spit_browser.py` |
| Release Drafter (not #1386). | <ul><li>v8.0.0 (#1465), the new change template (`60161a1`) and two tests (`8b2125c`).</li></ul> | `.github/release-drafter.yml`, `.github/workflows/release_drafter.yml`, `.github/workflows/release_drafter_pr.yml`, `tests/ci/test_release_drafter_workflow.py` |
| Docstring bot (not #1386). | <ul><li>create-pull-request 8.1.4 (#1466).</li></ul> | `.github/workflows/bi_weekly_gd_docstrings.yml` |

**Where to start:** `spit.py` top to bottom: the settings, then `flight_at()` and the two checks, then the CSS and SVG. Then `build_parts()` for the layers and the two test files. Then the `change-template` line in `.github/release-drafter.yml`, which can affect deploys. The two HTML files are generated.

### Assessment against linked issues

| Issue | Objective | Addressed | Explanation |
|---|---|---|---|
| <https://github.com/ikostan/SkyLockAssault/issues/1386> | Every 6 s Godot's jaw drops open and three crates fly from his mouth into the hopper | ✅ | Key Changes 1–2; generator and browser tests. |
| <https://github.com/ikostan/SkyLockAssault/issues/1386> | The crates show on the black face and disappear only inside the hopper | ✅ | Grey outline; the hopper's front covers a landed crate. Each crate is hidden once it lands: the first by 2.0 s, the third at 2.35 s. |
| <https://github.com/ikostan/SkyLockAssault/issues/1386> | The hopper's count balances; the rest of the scene is unchanged | ✅ | 6 in and 6 out per 12 s; the logo is the same byte for byte except the jaw's class. |
| <https://github.com/ikostan/SkyLockAssault/issues/1386> | The jaw never moves while the tear is on it | ✅ | Checked by the generator, and every 0.02 s of the 12 s loop in the browser. |
| <https://github.com/ikostan/SkyLockAssault/issues/1386> | Drift check, player-page check and `--check` pass | ✅ | Locally on `9a59c24`, and in CI on `1868c52` and `8b2125c`. |
| <https://github.com/ikostan/SkyLockAssault/issues/1386> | All GUT, gdUnit4, Playwright, and lint jobs pass, with no test cases removed | ⏳ | The whole pipeline passes on `1868c52` and `8b2125c`; the run on `9a59c24` hasn't finished. GUT, gdUnit4 and GDScript lint are skipped, as no GDScript changed. |
| <https://github.com/ikostan/SkyLockAssault/issues/1386> | The PR's milestone note is added under `files/docs/milestones/` | ✅ | This note. |
| <https://github.com/ikostan/SkyLockAssault/issues/1386> | No file in the change is over 1000 lines | ✅ | The largest is 608 lines (`test_shell.html`). |
| <https://github.com/ikostan/SkyLockAssault/issues/1386> | The `Web` export checked by hand in Chrome, Firefox and Safari, then the itch.io page | ⏳ | Not done yet; itch.io only after the merge and deploy. |
| <https://github.com/ikostan/SkyLockAssault/issues/1386> | Godot's logo usage guidelines checked before shipping | ⏳ | Not done yet. |

---

## Contributors

### Human contribution (@ikostan)

- **Planning**
  - Came up with the machine (#1382), with the Godot logo as a part of it, and kept filling the hopper as a task of its own, after the hopper (#1392) and the tear (#1385) it depends on.
  - Approved #1386's scope, test matrix and acceptance criteria: the jaw's timing, three crates per spit, the balance with the hopper's gate, no clash with the tear.
- **Decisions**
  - Chose one spit per gear turn after 2 s and 4 s felt too busy.
  - Took the two Dependabot bumps into this branch, so the Release Drafter 8 failure showed up on this PR and not on `main`.
  - Chose to fix the Release Drafter config rather than go back to v7.
- **Review triage, testing and CI investigation**
  - Spotted the failing Release Drafter job, tracked it to the run's log, questioned the proposed fix against both workflow files, then applied it (`60161a1`); its job has passed since.
  - Had @copilot fix both DeepSource findings.
  - Went through Sourcery's findings one by one, applied the fixes (`85d6bf0`, `9a59c24`) and resolved all three threads.
  - Had @coderabbitai write extra tests for the PR (`8b2125c`), then had them reviewed before keeping them.
  - Asked for this note and the check of the open findings.
- **Coordination**
  - Created the branch, integrated and committed the change (`42bc3f1`), merged the bumps, opened #1467 and linked its issues.
  - Controls the pushes, review, CI and the merge.

### Bots / AI contributions

- **@claude (Opus 5.6)**: the cause and fix of the Release Drafter failure; the review of CodeRabbit's tests, the zero-setting checks and the check of each finding.
- **@copilot**: docstrings for DeepSource's two findings (`c0d00fa`, `1868c52`).
- **@coderabbitai**: reviewed up to `85d6bf0` with no code findings; wrote 14 more test runs (`8b2125c`); flagged the mixed scope.
- **@qodo-code-review**: 4 findings: the Release Drafter failure (fixed), the lip size in two places and very short flights (open), and the checks still to do before shipping.
- **@sourcery-ai**: checked #1386 and #1382; 3 findings: the zero settings (fixed), the missing note (fixed) and one not valid.
- **@deepsource-io**: static analysis; 2 docstring findings, both fixed.
- **@dependabot**: the Release Drafter and create-pull-request bumps (#1465, #1466).
