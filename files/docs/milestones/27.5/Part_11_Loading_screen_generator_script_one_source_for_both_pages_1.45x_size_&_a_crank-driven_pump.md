<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# Loading screen: generator script, one source for both pages, 1.45x size and a crank-driven pump

## PR Summary

**Title:** Add loading machine generator and tests  
**PR:** [#1389](https://github.com/ikostan/SkyLockAssault/pull/1389) (open, head `d7029008`)  
**Branch:** `loading-screen-generator-script-one-source-for-both-pages-145x-size-and-a-crank-driven-pump` → `main`  
**Author:** @ikostan  
**Resolves:**

- [#1383 – [TASK] Loading screen: generator script, one source for both pages, 1.45x size and a crank-driven pump](https://github.com/ikostan/SkyLockAssault/issues/1383)

**Milestone:** Milestone 27.5: Separate test-only web code from production builds  
**Labels:** `web`, `testing`, `CI/CD`, `python`

### Purpose

Sub-task 1 of the #1382 epic. The loading-screen gears in `custom_shell.html` and `test_shell.html` were 256 px wide and drove nothing, and every change to them was made by hand in both pages.

This PR adds `.github/scripts/build_loading_machine.py`, which writes the loading-screen machine into both pages between marker pairs it owns, so the two pages can't drift apart and CI catches a page that wasn't regenerated. It also makes the gears 1.45x bigger and adds the first part the gears drive: a pump worked by a crank pin on gear 1, with a piston, a spring, a pressure gauge and steam.

| Preset | Page | Before | After |
|---|---|---|---|
| `Web` (players) | `custom_shell.html` | Five gears, 256 px wide, driving nothing | Gears drawn 1.45x bigger in an 829 px `<svg>`; pump driven by gear 1 |
| `Web_benchmark` | `custom_shell.html` | Same as `Web` | Same as `Web` |
| `Web_test` | `test_shell.html` | Same gears | Same as `Web`: the generated blocks are identical in both pages |
| `Web_thread_off` | `test_shell.html` | Same as `Web_test` | Same as `Web_test` |

---

## Key Changes

### 1. Generator (`.github/scripts/build_loading_machine.py`, new)

- Python 3, standard library only, PolyForm header. Lives with the other web-build helpers in `.github/scripts/`.
- Writes three blocks into both pages, between marker pairs it owns: the machine's CSS (`/* LOADING-MACHINE:CSS:START */` … `END`), the gears `<svg>` opening tag (`<!-- LOADING-MACHINE:SVG:START -->` … `END`) and the machine's SVG (`<!-- LOADING-MACHINE:PARTS:START -->` … `END`). The traced gears and their #1381 CSS stay outside the markers.
- Running it again changes nothing. `--check` writes nothing and exits 1, naming each stale page.
- Exits 2 and writes nothing when a page's markers are broken or the generated CSS breaks a rule:
  - each marker appears exactly once, START before END (`bb05f40e`), and no pair sits inside another pair's block (`afe33958`);
  - each START is the last thing on its line, checked by counting the replacements, so a block can't be skipped silently (`e83ffe1b`);
  - every keyframe stop is between 0% and 100%; the check reads only the keyframe selectors, across lines, and accepts `from`, `to`, lists and `.5%`-style numbers (`039807fd`), with ASCII digits only and a digit after any decimal point (`b74105ee`);
  - motion uses `transform` only, never the separate `rotate` / `translate` / `scale` properties (Chrome/Edge 104+); other properties, such as `opacity`, may be animated (`e9ec7da5`);
  - letter case is ignored in `@keyframes`, property names and `from` / `to`, as in CSS (`40747efd`).
- Renders every page before writing any, so a broken page can't leave the other one rewritten (`4f25f9ae`).

### 2. Bigger gears and the pump (both pages, `f812742b`)

- Gears `<svg>`: `viewBox="-650 0 2860 960"`, `width="829"`, `overflow: visible`. Fixed, not tied to the window.
- The gears themselves are drawn 1.45x bigger (their 1280-unit area: 256 → about 371 px). The `<svg>` grew more, 256 → 829 px (about 3.24x), because the `viewBox` grew too, to make room for the machine.
- Pump, on the gears' 6 s clock (`PERIOD`):
  - crank pin on gear 1 (radius 95), turning counter-clockwise on screen with the gear;
  - connecting rod (420 units) to a piston that slides in a cylinder on gear 1's centre line; the crank-slider motion is computed in the script and written as 48 keyframes per turn;
  - a 7-coil spring between the cylinder wall and the piston, scaled with it (`vector-effect: non-scaling-stroke` keeps the coil thickness);
  - a pressure gauge whose needle swings from −60° to +60° as the spring gets shorter;
  - two steam puffs that rise and fade once per stroke, the second 0.35 s ahead of the first.
- Flat style like the gears: black shapes, details in `#3d3d3d`.

### 3. Guide (`files/docs/Loading_Screen_Machine.md`, new, `f812742b`, `e9ec7da5`)

- What is on the screen, the three marker pairs, how to run the generator and its check, the rules it keeps, how to add a part, and the size. Linked from the README docs table (row 15).

### 4. Generator tests (`tests/ci/test_loading_machine.py`, new, 46 tests)

- `--check` passes on the committed pages, fails on a hand-edited page without writing it, ignores changes outside the markers, and reports every stale page.
- Writing fixes a stale page; missing, duplicate, extra, swapped, badly laid-out and overlapping markers stop the generator; a broken page stops every write.
- Idempotent; each marker once per page and outside every `TEST-ONLY` block; identical blocks in both pages.
- Keyframe stops and the `transform`-only rule, on the committed CSS and through the validator (15 broken cases; 1 good case with three rules, including upper-case ones).
- Fixed SVG size; crank pin positions and rod length; one stroke per gear turn; the gears' hand-written `animation-duration` equals `PERIOD` in both pages.
- Invalid generated CSS leaves the page untouched in write mode.

### 5. Browser tests (`tests/ci/test_web_test_shell.py`, 4 new tests × 2 pages)

- `test_loading_machine_renders`: every pump part is drawn and the gears fit in a 1280 x 720 window.
- `test_pump_moves_with_gear_1`: the crank pin turns −15° in 0.25 s around gear 1 (counter-clockwise, 6 s per turn) and the piston moves.
- `test_pump_spring_and_gauge_follow_piston`: at the two dead centres the spring is compressed or at rest, and the gauge reads +60° or −60°.
- `test_pump_steam_appears_late_and_clears_for_next_turn`: the puffs peak at staggered times, and the first has faded just before the turn ends.

---

## Design Decisions

- **One generator, markers it owns.** The machine is written, not hand-edited, and `--check` in CI catches a page that wasn't regenerated. The traced gears stay hand-written outside the markers (#1383 out of scope).
- **`.github/scripts/`, not `tools/` or `scripts/`.** It sits with the other web-build helpers; `scripts/` is the game's GDScript.
- **Computed keyframes, no JavaScript.** Godot exports only the shell page, so the crank-slider motion is computed in Python and written as 48 CSS keyframes per turn.
- **`transform` for motion, in every supported browser.** The separate `rotate` / `translate` / `scale` properties need Chrome/Edge 104+, and the README supports Chrome and Edge 90+ (CodeRabbit on #1380). `opacity` is fine and is allowed.
- **Fixed size.** The gears `<svg>` is 829 px wide whatever the window, so a part drawn over the logo (the oil tear, #1385) keeps its place.
- **Fail closed.** A badly laid-out marker, an unreadable `@keyframes` rule or a broken page stops the generator with exit 2 instead of being skipped or half-written.
- **A test for the gear clock instead of generating the gear CSS.** The gears' `6s` lives outside the markers, so `test_gears_turn_on_the_generator_clock` keeps it equal to `PERIOD` rather than moving the gear CSS into the generator.
- **Sourcery findings rejected:** "pump pin slips against gear" (gear 1 sits inside a `scale(0.1,-0.1)` group, so `spin-cw` turns it counter-clockwise on screen, like the pin; measured −30° in 0.5 s), and "concurrent edits get overwritten" (a local script that reads and writes within milliseconds; a re-read would not remove the race).
- **Out of scope (#1383):** conveyor, hopper, belt, carts, rails and tunnels (#1384); the oil tear (#1385); the Godot jaw spitting crates (#1386); changing the traced gears or the #1381 timing; #647 (custom boot splash).

**Behavior changes to expect:**

- All four presets: the loading-screen gears are drawn 1.45x bigger, in an 829 px wide `<svg>`, and a pump moves with gear 1 while the WASM loads. The GPU warning modal, the loading progress and the hand-off to the game are unchanged. No JavaScript added.

---

## Verification

| State | Result |
|---|---|
| Local, `tests/ci/test_loading_machine.py` and `tests/ci/test_web_test_shell.py` at `d7029008` (Playwright with Chromium) | 81/81 (46 generator tests, 35 shell tests including the 8 new pump tests) |
| Local, all of `tests/ci` at `d7029008` | 1047 passed. The same 13 failures and 374 errors as on `main` (`fe1d5b0d`, 993 passed): `test_update_gdscript_docs.py` needs `google-genai`, `test_docstrings_workflow.py` needs the CI environment, `test_salt_injection.py::test_injection_readonly_file` can't run as root. None touches this PR's files. |
| Local, drift check and player-page check (`tests/ci/test_player_shell.py`) at `d7029008` | 19/19 |
| Local, `build_loading_machine.py --check` at `d7029008` | Exit 0: both pages up to date |
| Local, Black on the script and `tests/ci` | Clean |
| Gear 1 vs crank pin direction (Chromium, animations paused) | Gear 1 turns −30° in 0.5 s (counter-clockwise on screen, 60°/s); the pin turns −15° in 0.25 s around gear 1's centre: same direction and speed |
| Spring and gauge at the dead centres (from the generator) | 0.375 s: needle 59.93°, spring scale 0.607; 3.375 s: needle −59.96°, scale 0.9999 |
| CI at `4d27c8d3` (first push) | Failed: CI/CD Infrastructure Tests, CI Injection Tests (the tests pointed at the old `tools/loading_screen/` path and the pages had no markers). Fixed in `f812742b`. |
| CI at `e9ec7da5` | Infrastructure tests, Markdown Lint, Build Web Artifact, CI & Security and Threaded Boot Check pass; Core Web Flows was still running. GUT, gdUnit4, GDScript lint and docstring jobs skipped (no GDScript changes). |
| CI at `fee026e4` / `5a8f6b0f` | `tests/ci/test_loading_machine.py` failed to load: a leftover `@pytest.mark.parametrize` sat on `test_gears_svg_has_the_fixed_size`. Fixed in `a66c4c0e`. |
| CI at `99afad46` | All jobs pass: Markdown Lint, both CI/CD Infrastructure Tests jobs, Build Web Artifact, and the Core Web Flows, CI & Security and Threaded Boot Check shards. GUT, gdUnit4, GDScript lint, docstring and Performance Benchmark jobs skipped (no GDScript changes). |
| CI at `d7029008` (head) | Pull Request Pipeline still pending when this note was updated. |

**Breaking the code on purpose** (local copy, undone after the run):

| Change | Fails |
|---|---|
| `pump-puff` 100% stop set to `opacity: 0.9` (the steam never fades) | `test_pump_steam_appears_late_and_clears_for_next_turn` on both pages. The first version of this test seeked to exactly 6 s, where the next turn's 0% stop already shows 0, and passed. |
| A space after `PARTS:START` plus a hand-edited gauge radius | Before `e83ffe1b`, `--check` exited 0. Now exit 2; `test_text_after_a_start_marker_stops_the_generator` |
| Stale first page, broken markers in the second, write mode | Before `4f25f9ae`, the first page was written. Now nothing is written; `test_a_broken_page_stops_every_write` |
| Gears set to `8s` in `custom_shell.html` | `test_gears_turn_on_the_generator_clock[custom_shell.html]` |
| `PERIOD = 5.0` in the generator | `test_gears_turn_on_the_generator_clock` on both pages |
| The old `validate_css()` put back | `test_validator_rejects_broken_css` `[leading-dot-negative]`, `[multiline]`, `[not-a-percentage]`, `[unclosed-rule]` |
| A `55.%` stop, or `55%` written with Arabic-Indic digits | Passed the validator before `b74105ee`. Now `[trailing-decimal-point]`, `[non-ascii-digits]` |
| `PARTS:START` moved above the SVG block, or `SVG:END` moved below the PARTS block | Before `afe33958`, the generator accepted the page and deleted the gears' `<svg>` tag. Now exit 2; `test_overlapping_marker_blocks_stop_the_generator` |
| `ROTATE: 30deg`, `Translate: 1px 2px`, or `@KEYFRAMES` with a 120% stop | Passed the validator before `40747efd`. Now `[rotate-upper-case]`, `[translate-mixed-case]`, `[keyframes-upper-case]` |

**Still to run by hand** (#1383 test matrix): the `Web` export served by `serve_web_export.py` in Chrome, Firefox and Safari, plus an older Chrome or Edge (90–103) if one is at hand: pump in step with gear 1, spring and gauge follow the piston, steam once per stroke; GPU warning modal, loading screen and hand-off to the game unchanged; no console errors. Then the itch.io page after the deploy from `main`. The web benchmark did not run on this PR.

---

## Review

| Reviewer | Finding | Outcome |
|---|---|---|
| CodeRabbit | Major (`build_loading_machine.py:50`): neither page had the `LOADING-MACHINE` markers, so the generator exited 2 | Fixed in `f812742b`. Marked addressed by CodeRabbit. Thread resolved. |
| CodeRabbit | Major (`test_loading_machine.py:24`): the tests pointed at `tools/loading_screen/build_loading_machine.py`, which doesn't exist | Fixed in `f812742b`. Marked addressed. Thread resolved. |
| CodeRabbit | Minor (`build_loading_machine.py:334`): a duplicate START or an extra END passed the marker check | Fixed in `bb05f40e` (each marker counted on its own, START before END). Marked addressed. Thread resolved. |
| CodeRabbit | Commit `4708df9a`: 5 new tests (stale-page reporting, invalid CSS in write mode, crank positions, spring and gauge, steam) and tighter keyframe cases | Kept. The steam test's last check couldn't fail (it seeked to exactly 6 s); fixed in `9b96456f`. |
| CodeRabbit | Minor (`build_loading_machine.py:362`): keep a replacement count as well as the marker checks | Fixed in `e83ffe1b`. Marked addressed. Thread resolved. |
| CodeRabbit | Minor (`Loading_Screen_Machine.md:65`): the rule says only `transform` is animated, but `pump-puff` animates `opacity` | Fixed in `e9ec7da5`. Marked addressed. Thread resolved. |
| CodeRabbit | Nitpick (`test_web_test_shell.py:469-471`): compare the pin with gear 1's own rotation, not only a fixed centre | Open: not done in this PR (Known Limitations). |
| CodeRabbit | Minor (`build_loading_machine.py:298`): `STOP` accepts `55.%`, which CSS can't read | Fixed in `b74105ee` (also non-ASCII digits). Thread resolved. |
| CodeRabbit | Minor (`build_loading_machine.py:362`): a pair inside another pair's block passes the marker checks | Fixed in `afe33958`: all spans checked before replacing anything. Thread resolved. |
| CodeRabbit | Minor (`Loading_Screen_Machine.md:66`): the separate-property check is case-sensitive, but CSS property names aren't | Fixed in `40747efd` (also `@KEYFRAMES` and `FROM` / `To`). Thread resolved. |
| CodeRabbit | Minor (this note, line 48): 829 px is not 1.45x the old 256 px; the 1.45x is the gears' scale | Fixed in `d7029008` (guide, this note and a test docstring). Thread resolved. |
| CodeRabbit | Pre-merge check: the description is the empty template | Open: fill it from this note, with `Closes #1383`. |
| Sourcery | Medium: a later failing page leaves earlier pages written | Fixed in `4f25f9ae`. Thread resolved. |
| Sourcery | Medium: a marker pair in the wrong layout passes as current | Fixed in `e83ffe1b`. Thread resolved. |
| Sourcery | High: the pump pin slips against gear 1 | Rejected with a reply: gear 1 turns counter-clockwise on screen inside the y-flipped group, like the pin (measured). Thread resolved. |
| Sourcery | Medium: concurrent edits get overwritten | Won't fix, with a reply. Thread resolved. |
| Sourcery | Medium ×2: multiline keyframes and `-.5%` stops evade the validator | Fixed in `039807fd`. Threads resolved. |
| Sourcery | Medium: gear and pump clocks can diverge | Fixed with `test_gears_turn_on_the_generator_clock` (`4f25f9ae`). Replied. Thread resolved. |
| Sourcery | Low (`Loading_Screen_Machine.md:68`): the `transform`-only rule contradicts `opacity` in `pump-puff` | Fixed in `e9ec7da5`. Thread resolved. |
| Sourcery | Low: milestone note missing; linked-issue check 13 "not addressed" | This note (`99afad46`). Replied. Thread resolved. |
| DeepSource | Docstring missing for `angle` (`test_web_test_shell.py:456`) | Fixed in `9b07ea67`. Thread resolved. |
| DeepSource | Docstring missing for `read_stroke` (`test_web_test_shell.py:480`) | Fixed in `9b96456f`. Thread resolved. |
| DeepSource | Function already defined (`test_loading_machine.py:386`): the new `test_validator_rejects_broken_css` was added at the end of the file, next to the old one | `fee026e4` removed the old body but left its decorator, so the file failed to load; `a66c4c0e` removed the decorator. Thread resolved. |
| DeepSource | Static analysis of `fe1d5b0...e9ec7da` | Grade A. Its autofix pushed Black and isort formatting (`8a57f7dc`, `5a8f6b0f`). |
| Qodo | Reviews paused for this account | No review. |

---

## Known Limitations / Follow-ups

- **The PR description is still the empty template.** With a squash merge, only issues named in it are closed, so it needs `Closes #1383`. CodeRabbit's description check fails until then.
- **CI at the head (`d7029008`)** was still pending when this note was updated; it passed at `99afad46`.
- **By-hand rows of the #1383 matrix** are still open (see Verification), and the web benchmark did not run on this PR.
- **The pump test doesn't read gear 1's own rotation** (CodeRabbit nitpick). The pin is checked against a fixed −15° per 0.25 s; if gear 1 stopped or reversed, the test would still pass.
- **The gears' start delays** (−5.9583 s and so on) are worked out from 6 s by hand. The clock test fails if `PERIOD` changes, but it doesn't check the delays.
- **mypy reports "Cannot infer type of lambda"** in `render()`. It was there before this PR's fixes and is left as is.
- **Rest of #1382:** conveyor, hopper, belt, carts and tunnels (#1384), the oil tear (#1385) and the Godot jaw spit (#1386).

---

## Reviewer's Guide

### File-Level Changes

| Change | Details | Files |
|---|---|---|
| Generator. | <ul><li>Three marked blocks in both pages; `--check`.</li><li>Marker, CSS and write-all-or-nothing safeguards.</li></ul> | `.github/scripts/build_loading_machine.py` |
| Bigger gears and the pump. | <ul><li>829 px gears `<svg>`, bigger `viewBox`.</li><li>Pump CSS and SVG, generated.</li></ul> | `custom_shell.html`, `test_shell.html` |
| Guide. | <ul><li>Generator, rules, adding a part, size.</li><li>README link.</li></ul> | `files/docs/Loading_Screen_Machine.md`, `README.md` |
| Generator tests. | <ul><li>46 tests: check, markers, rules, geometry, gear clock.</li></ul> | `tests/ci/test_loading_machine.py` |
| Browser tests. | <ul><li>Render, pin direction, spring and gauge, steam; both pages.</li></ul> | `tests/ci/test_web_test_shell.py` |

**Where to start:** the generator's docstring and `pump()`, then `render()`, `validate_css()` and `main()`. Then run `python .github/scripts/build_loading_machine.py --check`: the HTML diff is only the three marked blocks, identical in both pages. Then `test_loading_machine.py`, and the four pump tests at the end of `test_web_test_shell.py`.

### Assessment against linked issues

| Issue | Objective | Addressed | Explanation |
|---|---|---|---|
| <https://github.com/ikostan/SkyLockAssault/issues/1383> | `build_loading_machine.py` writes both pages, and `--check` fails on a hand-edited or stale page | ✅ | Key Changes 1; `test_check_fails_on_a_hand_edited_page`, `test_check_reports_all_stale_pages_without_writing`. |
| <https://github.com/ikostan/SkyLockAssault/issues/1383> | Gears `<svg>` at 1.45x; the whole machine fits in a 1280 x 720 window | ✅ | Key Changes 2; `test_gears_svg_has_the_fixed_size`, `test_loading_machine_renders` on both pages. |
| <https://github.com/ikostan/SkyLockAssault/issues/1383> | Pump moves in step with gear 1: one stroke per gear turn, spring, gauge and steam follow it | ✅ | Key Changes 2 and 5; direction measured against gear 1; gear clock test. The by-hand browser check is still open. |
| <https://github.com/ikostan/SkyLockAssault/issues/1383> | Drift check and player-page check pass | ✅ | 19/19 locally at the head. |
| <https://github.com/ikostan/SkyLockAssault/issues/1383> | All GUT, gdUnit4, Playwright, and lint jobs pass, with no test cases removed | ⏳ | No test case removed. Playwright, Markdown Lint and the infrastructure tests pass at `99afad46`; GUT and gdUnit4 skipped (no GDScript changes); CI at the head (`d7029008`) still pending when this note was updated. |
| <https://github.com/ikostan/SkyLockAssault/issues/1383> | The PR's milestone note is added under `files/docs/milestones/` | ✅ | This note. |

---

## Contributors

### Human contribution (@ikostan)

- **Planning**
  - Drove the design of the #1382 machine through the prototype: what the pump does, the 1.45x size, that nothing appears from nowhere.
  - Approved #1382 and its sub-tasks #1383–#1386 in Milestone 27.5, and set #1383's scope: the marker pairs, `--check`, the two CSS rules, the pump, the out-of-scope list and the test matrix.
- **Decisions**
  - Chose `.github/scripts/` for the generator, the fixed 1.45x size, and the `transform`-only rule carried over from #1380.
  - Decided which of Sourcery's eight findings to fix and which to reject, and kept CodeRabbit's added tests.
- **Implementation**
  - Committed and pushed `4d27c8d3`, `f812742b`, `bb05f40e`, `9b07ea67`, `9b96456f`, `e83ffe1b`, `4f25f9ae`, `039807fd`, `e9ec7da5`, `fee026e4`, `a66c4c0e` and this note (`99afad46`), applying each fix by hand.
  - Approved each of the four pushes for CodeRabbit's third review, one at a time.
- **Review triage**
  - Worked through CodeRabbit's three reviews, Sourcery's findings and DeepSource's three comments; posted the replies on the rejected Sourcery threads and resolved the threads.
- **Testing and CI**
  - Chased the unresolved-conversation count on the PR page and removed the leftover decorator that stopped `test_loading_machine.py` from loading (`a66c4c0e`).
- **Coordination**
  - Approved each fix one at a time, kept #1383's scope, and controls the merge.

### Bots / AI contributions

- **@claude (Opus 5.5)**
  - In an earlier session: built the prototype, drafted #1382–#1386, and wrote the generator, the pump, the marked blocks in both pages, the guide and the first tests, committed by @ikostan as `4d27c8d3` and `f812742b`; then the marker-pair fix (`bb05f40e`) and the `angle` docstring (`9b07ea67`).
  - In this session: reviewed CodeRabbit's tests, found the steam check that couldn't fail, and wrote the fix and the `read_stroke` docstring (`9b96456f`).
  - Assessed Sourcery's eight findings (measured gear 1's direction to reject "pin slips"), wrote the five fixes committed as `e83ffe1b`, `4f25f9ae`, `039807fd`, `e9ec7da5`, and drafted the thread replies.
  - Found why `test_loading_machine.py` stopped loading, broke the code on purpose to show each new check catches it, and wrote this note.
  - Pushed four commits for CodeRabbit's third review, each after @ikostan's go-ahead: `b74105ee` (`55.%` and non-ASCII stops), `afe33958` (overlapping marker blocks), `40747efd` (letter case), `d7029008` (1.45x wording).
- **@coderabbitai**
  - Reviewed three times: 2 major (missing markers, old script path) and 7 minor findings, all fixed; 1 nitpick (compare with gear 1's own rotation), open. Flagged the empty description.
  - Added commit `4708df9a` with 5 new tests and tighter keyframe cases.
- **@sourcery-ai**
  - Reviewed `4708df9a`: 8 findings (1 high, 6 medium, 1 low); 6 fixed, 2 rejected with replies. Posted the reviewer's guide, the linked-issue check (#1383) and the missing-milestone-note finding.
- **@deepsource-io**
  - Static analysis: grade A; 3 comments (two missing docstrings, one function defined twice), all fixed. Its autofix pushed `8a57f7dc` and `5a8f6b0f` (Black and isort).
- **@github-actions**
  - Release Drafter updated the draft release notes on each push.
