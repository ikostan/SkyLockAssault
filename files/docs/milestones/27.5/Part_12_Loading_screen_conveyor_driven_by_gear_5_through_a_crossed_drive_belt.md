<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# Loading screen: conveyor driven by gear 5 through a crossed drive belt

## PR Summary

**Title:** Loading screen: conveyor driven by gear 5 through a crossed drive belt  
**PR:** not opened yet  
**Branch:** `feature/1384-conveyor-drive-belt` → `main`  
**Author:** @ikostan  
**Resolves:**

- [#1384 – [TASK] Loading screen: conveyor driven by gear 5 through a crossed drive belt](https://github.com/ikostan/SkyLockAssault/issues/1384)

**Milestone:** Milestone 27.5: Separate test-only web code from production builds  
**Labels:** `web`, `GUI`, `TASK`

### Purpose

Sub-task 2 of the #1382 epic (split in three: this task, #1390 and #1392). After #1383 the loading-screen machine had a generator, the bigger gears and a pump on gear 1, but gear 5, on the right of the gear train, drove nothing.

This PR adds, through the generator, a conveyor under gear 5 with gear 5's bottom teeth resting on its belt, and a crossed drive belt from gear 5's axle to the conveyor's left roller. The belt runs empty for now: the carts come in #1390, the hopper and its crates in #1392. Its speed, set here, is what they are timed off.

| Preset | Page | Before | After |
|---|---|---|---|
| `Web` (players) | `custom_shell.html` | Gears and the pump; gear 5 drives nothing | Conveyor and crossed drive belt, driven by gear 5 |
| `Web_benchmark` | `custom_shell.html` | Same as `Web` | Same as `Web` |
| `Web_test` | `test_shell.html` | Same as `Web` | Same as `Web`: the generated blocks are identical in both pages |
| `Web_thread_off` | `test_shell.html` | Same as `Web_test` | Same as `Web_test` |

---

## Key Changes

### 1. Conveyor (`.github/scripts/build_loading_machine.py`, `conveyor()`)

- Under gear 5 (centre 1100.5, 653; tip radius 92.2). The belt's top face is level with gear 5's bottom tip.
- Belt speed = gear 5's tip speed: 2π × 92.2 / 6 s ≈ 96.55 units/s.
- Two rollers of radius 92.2 / 3 ≈ 30.73, so they turn 3 times per gear turn (1080° per 6 s), clockwise, with their rims at the belt's speed.
- Moving belt marks (`stroke-dashoffset`), 8 pairs per gear turn.
- Legs and a base on a ground line at y = 932 (`GROUND`), where #1390 lays the rails.

### 2. Crossed drive belt (same script, `drive_belt()`)

- A pulley on gear 5's axle (radius 45, turning −360° per 6 s with gear 5, counter-clockwise) and one on the left roller (radius 15, turning with the roller). 45 × 1 turn = 15 × 3 turns, so the belt runs at one speed on both: 2π × 45 / 6 s ≈ 47.12 units/s.
- The belt is crossed, because gear 5 turns counter-clockwise and the roller must turn clockwise for the conveyor's top to run right. The two internal tangents, which tangent the belt leaves gear 5 by, and the arc flags are computed in the script; the path is written in the direction the belt runs.
- Drawn bold in the background grey (24 black, 16 grey) with moving black marks, 5 pairs per gear turn, so it shows over gear 5's black body at real size.

### 3. Belts loop without a seam

- A dashed path restarts its pattern where it starts and ends. If a belt is not a whole number of mark pairs long, a mark is cut short there and jumps as the belt moves.
- `place_left_roller()` moves the left roller from x = 1060 to the nearest spot where the drive belt is a whole number of pairs long (x ≈ 1049.87, 9 pairs), solving the crossed-belt length by bisection. `place_right_roller()` does the same for the conveyor belt (x ≈ 1688.53, 21 pairs).
- The marks also move a whole number of pairs per gear turn, so each belt's animation loops on the 6 s clock. The dash and offset numbers are written with 4 decimals; with 2, the rounding showed up as 15.999 cycles per 12 s.

### 4. Guide (`files/docs/Loading_Screen_Machine.md`)

- "What is on the screen" lists the conveyor and drive belt; "Adding a part" has a new step on looping belt marks.

### 5. Generator tests (`tests/ci/test_loading_machine.py`, 9 new tests)

They read the geometry and speeds back from the written page, not from the generator's constants.

- `test_conveyor_belt_runs_at_gear_5_tip_speed`
- `test_rollers_turn_three_times_per_gear_turn_at_belt_speed`
- `test_drive_belt_runs_at_the_same_speed_on_both_pulleys`
- `test_belt_marks_loop_without_a_seam` (conveyor belt, drive belt)
- `test_belt_roller_and_pulley_cycles_divide_12_s`
- `test_drive_belt_is_crossed_and_tangent_to_both_pulleys`: radii, tangency, the runs cross between the pulleys, and the belt moves the way each pulley turns.
- `test_gear_5_rests_on_the_belt_between_the_rollers`
- `test_conveyor_stands_on_the_ground_inside_the_view`

### 6. Browser tests (`tests/ci/test_web_test_shell.py`, 2 new tests × 2 pages, 1 extended)

- `test_loading_machine_renders`: now also checks that the conveyor, both rollers, the belt marks, the drive belt, its pulley and marks are drawn. No check removed.
- `test_conveyor_is_driven_by_gear_5`: in 0.25 s, gear 5 itself (read from its screen matrix) and its pulley turn −15°, and both rollers turn +45°.
- `test_belt_marks_move_with_the_belts`: the conveyor path runs right along the top, and its marks move at gear 5's tip speed; the drive marks move at the pulleys' rim speed.

---

## Design Decisions

- **Everything on the 6 s clock.** The rollers turn 1080° and the marks move whole pairs per 6 s, all with the shared `.anim` duration, instead of separate 2 s or 0.75 s animations. Every new cycle divides 12 s.
- **Rollers placed for the marks, not the other way round.** The issue fixes the speeds, the pulley sizes and the 8 pairs per turn on the conveyor, so the roller positions take the small change instead (about 10 units each).
- **5 mark pairs per turn on the drive belt.** With 4, as in the prototype, the nearest whole-pairs spot moved the left roller 22 units right (x ≈ 1082) or 71 left; with 5 it moves about 10 units from the prototype's 1060. The marks are 28 units long instead of 35.
- **The belt's top face on gear 5's tip line.** In the prototype the belt's centre line was there, so the belt covered the gear's bottom tip by 8 units.
- **`stroke-dashoffset` for the belts, `transform: rotate()` for the wheels.** Both are allowed by the generator's rules; no separate `rotate` property.
- **Out of scope (#1384):** carts, rails, tunnels and shutters (#1390); hopper, gate and crates (#1392); the oil tear (#1385); the Godot jaw spit (#1386).

**Behavior changes to expect:**

- All four presets: a conveyor and a crossed drive belt turn with gear 5 while the WASM loads. The GPU warning modal, the loading progress and the hand-off to the game are unchanged. No JavaScript added.

---

## Verification

| State | Result |
|---|---|
| Local, `tests/ci/test_loading_machine.py` (Python 3.13) | 55/55 (46 existing, 9 new) |
| Local, `tests/ci/test_web_test_shell.py` (Playwright, Chromium) | 39/39, including the 4 new runs and the extended render test on both pages |
| Local, all of `tests/ci` | 1446 passed, 1 failed: `test_salt_injection.py::test_injection_readonly_file`, which fails on `main` too when run as root |
| Local, drift check and player-page check (`tests/ci/test_player_shell.py`) | Pass |
| Local, `build_loading_machine.py --check` | Exit 0: both pages up to date |
| Local, Black on the script and the two test files | Clean |
| Rendered frames (Chromium, animations paused) | Gear 5's bottom tip on the belt; drive belt visible over gear 5; no mark seam on either belt |
| CI | Not run yet: the branch is not pushed |

**Breaking the code on purpose** (local copy, undone after the run):

| Change | Fails |
|---|---|
| Rollers turn `rotate(-1080deg)` | `test_rollers_turn_three_times_per_gear_turn_at_belt_speed`, `test_drive_belt_runs_at_the_same_speed_on_both_pulleys`, `test_conveyor_is_driven_by_gear_5` on both pages |
| Right roller left at the nominal x = 1700 | `test_belt_marks_loop_without_a_seam[conveyor-belt]` |
| Drive belt's roller arc with sweep flag 0 | `test_drive_belt_is_crossed_and_tangent_to_both_pulleys` |
| Belt raised 8 units into gear 5 | `test_gear_5_rests_on_the_belt_between_the_rollers` |
| Roller pulley half of gear 5's, not a third | The generator stops (no whole-pairs spot); every page test fails |
| Conveyor marks run backwards (positive offset) | `test_belt_marks_move_with_the_belts` on both pages |
| Gear 5's pulley turns clockwise | `test_conveyor_is_driven_by_gear_5` on both pages |

**Still to run by hand** (#1384 test matrix): the `Web` export in Chrome, Firefox and Safari, watching a few loops: belt, rollers and drive belt turn with gear 5 at matching speeds and in the right directions; no console errors. Then the itch.io page after the deploy from `main`. The web benchmark has not run on this branch.

---

## Review

No review yet: the PR is not opened.

---

## Known Limitations / Follow-ups

- **CI and the by-hand browser rows** of the #1384 matrix are still to run.
- **Gear 5's centre and radius** (`G5`) are measured from its traced path and written in the script, like `G1`; the tests use the same numbers, so a change to the traced gears would need both updated.
- **The pulley's turn is not phase-locked to gear 5's teeth.** It turns at gear 5's speed, but its notch has no fixed angle to the gear's teeth; it doesn't show.
- **Rest of #1382:** carts, rails, tunnels and shutters (#1390), then hopper and crates (#1392); the oil tear (#1385) and the Godot jaw spit (#1386).

---

## Reviewer's Guide

### File-Level Changes

| Change | Details | Files |
|---|---|---|
| Conveyor and drive belt. | <ul><li>`conveyor()`, `conveyor_belt()`, `drive_belt()`, `turning()`.</li><li>Rollers placed for seamless marks: `crossed_belt_length()`, `place_left_roller()`, `place_right_roller()`.</li></ul> | `.github/scripts/build_loading_machine.py` |
| Generated blocks. | <ul><li>New CSS and SVG between the existing markers, identical in both pages.</li></ul> | `custom_shell.html`, `test_shell.html` |
| Guide. | <ul><li>What is on the screen; looping belt marks.</li></ul> | `files/docs/Loading_Screen_Machine.md` |
| Generator tests. | <ul><li>9 tests: speeds, cycles, seams, crossed-belt geometry, layout.</li></ul> | `tests/ci/test_loading_machine.py` |
| Browser tests. | <ul><li>Directions and speeds on both pages; render test extended.</li></ul> | `tests/ci/test_web_test_shell.py` |

**Where to start:** the `# ---- conveyor` section of the generator, top to bottom, then `drive_belt()`. Run `python .github/scripts/build_loading_machine.py --check`: the HTML diff is only inside the marked blocks. Then the `# ---- conveyor (#1384)` section at the end of `test_loading_machine.py`, and the two new tests at the end of `test_web_test_shell.py`.

### Assessment against linked issues

| Issue | Objective | Addressed | Explanation |
|---|---|---|---|
| <https://github.com/ikostan/SkyLockAssault/issues/1384> | The conveyor is visibly driven by gear 5 through the crossed drive belt; belt, rollers and pulleys turn at matching speeds and in the right directions | ✅ | Key Changes 1–2; speed, direction and crossed-belt tests, in Python and in the browser. The by-hand browser check is still open. |
| <https://github.com/ikostan/SkyLockAssault/issues/1384> | The whole scene loops every 12 s with no jump | ✅ | Key Changes 3; `test_belt_roller_and_pulley_cycles_divide_12_s`, `test_belt_marks_loop_without_a_seam`. |
| <https://github.com/ikostan/SkyLockAssault/issues/1384> | Drift check, player-page check and `--check` pass | ✅ | Locally. |
| <https://github.com/ikostan/SkyLockAssault/issues/1384> | All GUT, gdUnit4, Playwright, and lint jobs pass, with no test cases removed | ⏳ | No test case removed; Playwright and the CI tests pass locally. CI not run yet; no GDScript changes. |
| <https://github.com/ikostan/SkyLockAssault/issues/1384> | The PR's milestone note is added under `files/docs/milestones/` | ✅ | This note. |

---

## Contributors

### Human contribution (@ikostan)

- **Planning**
  - Drove the #1382 machine's design through the prototype, including asking for the drive belt to be made visible at real size, which set its bold grey look and the 45 / 15 pulleys.
  - Split the old #1384 into three tasks before more work (this one, #1390 and #1392), kept all three in Milestone 27.5, and asked for a picture of each task's parts in its issue.
- **Decisions**
  - Set #1384's scope: conveyor and crossed drive belt only, the belt speed the later tasks are timed off, the 12 s loop, and the test matrix.
- **Testing and coordination**
  - Attached the issue's GIFs by hand, and controls review, CI and the merge.

### Bots / AI contributions

- **@claude (Opus 5.5)**
  - In an earlier session: built the prototype and drafted #1384.
