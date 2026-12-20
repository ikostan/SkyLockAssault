<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# Loading screen: carts on rails between two tunnels with roll-up shutters

## PR Summary

**Title:** Add carts, rails, tunnels and roll-up shutters to the loading screen  
**PR:** not opened yet  
**Branch:** `loading-screen-carts-on-rails-between-two-tunnels-with-roll-up-shutters` → `main`  
**Author:** @ikostan  
**Resolves:**

- [#1390 – [TASK] Loading screen: carts on rails between two tunnels with roll-up shutters](https://github.com/ikostan/SkyLockAssault/issues/1390)

**Milestone:** Milestone 27.5: Separate test-only web code from production builds  
**Labels:** `web`, `GUI`, `TASK`

### Purpose

A sub-task of the #1382 epic, split from #1384. After #1384 a conveyor ran under gear 5, driven by it, but nothing took anything away from its end.

This PR first splits the generator and its tests into files under 1000 lines (the generator had grown to 970 lines and its tests to 1112 and 947; the railway would have taken them past 1500), then adds, through the generator, a cart railway between two tunnels. Two carts take turns: a cart rolls out of the left tunnel, passes under the whole conveyor, brakes to a stop under the conveyor's end, waits there and rolls into the right tunnel. One cart stops under the conveyor's end every 2 s, the rhythm the crates in #1392 will match. A roll-up shutter in each tunnel's arch is up before a cart reaches it and comes down after it has passed, and a cart goes back from the right tunnel to the left one only while both shutters are down, so no cart appears or vanishes in view. The carts run empty for now.

| Preset | Page | Before | After |
|---|---|---|---|
| `Web` (players) | `custom_shell.html` | Gears, pump with its steam cloud, conveyor and drive belt, oil tear; nothing at the conveyor's end | Rails between two tunnels with roll-up shutters; two carts taking turns under the conveyor's end every 2 s |
| `Web_benchmark` | `custom_shell.html` | Same as `Web` | Same as `Web` |
| `Web_test` | `test_shell.html` | Same as `Web` | Same as `Web`: the generated blocks are identical in both pages |
| `Web_thread_off` | `test_shell.html` | Same as `Web_test` | Same as `Web_test` |

---

## Key Changes

### 0. The generator and its tests split into files under 1000 lines (first commit, no behaviour change)

- **Generator:** each part in its own module in `.github/scripts/loading_machine/`: `style.py` (colours, the 6 s clock, `viewBox` and size, gears 1 and 5, the ground line), `pump.py`, `conveyor.py`, `tear.py`; the railway adds `railway_timing.py` and `railway.py`. `.github/scripts/build_loading_machine.py` keeps the markers, the CSS check, `build_css()`, `build_parts()` and the command line, and imports the package directly: Python puts a script's own folder on the import path, so it still runs from any folder, and the tests' loader (`load_generator()`) adds that folder before loading it from its file. Standard library only, as before.
- **Generator tests:** `tests/ci/test_loading_machine.py` keeps `--check`, the markers, the CSS check and the sizes; `test_loading_machine_pump_conveyor.py` and `test_loading_machine_tear.py` take their parts; the railway's go in `test_loading_machine_railway.py`. Shared readers of the written page in `tests/ci/loading_machine_helpers.py`.
- **Browser tests:** `tests/ci/test_web_test_shell.py` keeps startup, the GPU warning and the overlays; `test_loading_screen_machine_browser.py` takes the machine (pump, conveyor, and now the railway) and `test_loading_screen_tear_browser.py` the tear and the window sizes. Shared pieces in `tests/ci/shell_helpers.py`. All stay directly in `tests/ci/`, as CI's browser shard runs `tests/ci/*.py`.
- **Fixtures** (`generator`, `pump_part`, `conveyor_part`, `tear_part`, `railway_part`, `railway_timing`, `exported_shell`, `shell_page`) in `tests/ci/conftest.py`. A test that changes a part's settings now changes them in that part's module; what it checks is unchanged.
- **Checked:** both pages byte-identical before and after (`--check`), the same 142 test cases (by name) pass, and all of `tests/ci` fails in the same 387 environment-only places as `main`. Largest file 398 lines after the split, 423 with the railway (`test_loading_screen_machine_browser.py`).

### 1. Rails and tunnels (`loading_machine/railway.py`, `railway()`, `arch()`)

- **Rails** on the ground line (`GROUND`, 932) from the left arch's outer edge to the right arch's: a 6-unit rail with its top at 918 (`RAIL_TOP`), level with the conveyor's base, on sleepers every 36 units.
- **Tunnels:** two arches centred at x = 850 and x = 2050 (`ARCH_X`). The left one stands between the gears and the conveyor's left leg, the right one inside the `viewBox`'s right edge (2210), so the `viewBox` is unchanged. Each is a black ring (26 units, `RING`) on two piers round a 180-unit opening (`OPENING`), with a keystone, `#3d3d3d` stone joints and an `#3d3d3d` line round the opening, dark (black) inside, and no wall around it.

### 2. Carts (`cart()` in `railway.py`; `rolling()`, `cart_x()` in `railway_timing.py`)

- **Look:** a black mine cart 140 units wide and 66 high (`CART_HALF`, `CART_H`), with a rim, a `#3d3d3d` band and rivets, and two wheels (radius 14) with a `#3d3d3d` ring and notch. An empty cart's rim passes 13 units under the conveyor's belt.
- **Timeline** (each cart's loop is 4 s, `CART_PERIOD`; cart 2 runs 2 s behind cart 1, `CART_TURN`):
  - 0–0.8 s: stands under the conveyor's end (`CART_STOP_X`, the outer edge of the belt round the right roller, x = 1735.26), as long as a crate needs to tip in (`CART_LEAVE`);
  - 0.8–1.5 s: rolls into the right tunnel, from rest to rest (`CART_IN`);
  - 1.818 s: goes back to the left tunnel, both shutters down (`cart_jump()`);
  - 2.2–4.0 s: rolls out of the left tunnel, under the whole conveyor, and brakes to a stop under its end (`CART_OUT`).
- **Motion:** each roll is computed, one keyframe every 0.05 s (`MOTION_STEP`), from rest to rest (`ease()`: speed zero at both ends; the two rolls are `leaving()` and `coming()`). The jump back is one stop with `animation-timing-function: steps(1, start)`, so nothing is drawn on the way.
- **Wheels** turn with the distance rolled, clockwise going right (`cart-wheel`), each about its own axle.

### 3. Shutters (`shutter()` in `railway.py`; `shutter_times()`, `shutter_open()` in `railway_timing.py`)

- A slatted black panel with `#3d3d3d` slats hangs in each opening from where the arch's round top starts (`SPRING_Y`) to the ground and slides up into a drum under the round top; a clip path keeps it inside the opening, so it disappears into the drum.
- Its timing is computed from the carts' rolls: the left shutter is up (in 0.25 s, `SHUTTER_ROLL`) before a cart starts rolling out, and comes down 0.05 s (`SHUTTER_MARGIN`) after the cart has passed its arch; the right one is up 0.05 s before a cart reaches its arch, and comes down 0.05 s after the cart is inside its opening. Each shutter rolls up once per cart, so it runs on a 2 s cycle.

### 4. The generator refuses broken timing (`check_carts()`, `cart_jump()` in `railway_timing.py`)

- Before anything is written: the carts never overlap; a cart never leaves the rails between the arches' middles; only one cart waits in the left tunnel at a time; and there are at least 0.1 s with both shutters down, for both carts, to send a cart back. The jump is the middle of that time (0.26 s now).

### 5. Loops and layers

- Carts and wheels: `.machine .anim.carts { animation-duration: 4s; }`, cart 2 with `animation-delay: -2s`. Shutters: `.machine .anim.shutters { animation-duration: 2s; }`. Both divide 12 s, so the scene still loops every 12 s.
- Drawn in this order: pump; the tunnels' dark insides and the rails; the carts; shutters, drums and arches; the conveyor and drive belt; the tear. The carts pass behind the conveyor's legs and go in and out behind the arches' piers.

### 6. Guide (`files/docs/Loading_Screen_Machine.md`)

- "One source: the generator" lists the part modules and the test files; "What is on the screen" lists the railway; "Rules the generator keeps" adds the railway's rules; "Adding a part" covers a module per part, the 4 s and 2 s cycles and a jump with `steps(1, start)`; "Size" says where the right arch ends.

### 7. Generator tests (`tests/ci/test_loading_machine_railway.py`, 12 new tests, 17 runs)

They read the written page, not the generator's constants, except where noted.

- `test_cart_and_shutter_cycles_divide_12_s`: carts 4 s, shutters 2 s, cart 2 delayed 2 s; every duration in the CSS divides 12 s.
- `test_railway_stops_run_forward_within_0_and_100_percent` (`cart-run`, `cart-wheel`, `shutter-left`, `shutter-right`): 0% to 100%, in order, no stop twice.
- `test_a_cart_stops_under_the_conveyors_end_every_2_s`: cart 1 at the conveyor's end (read from the belt's path and thickness) from 0 to 0.8 s, cart 2 from 2 to 2.8 s, neither at 1, 1.5, 3 or 3.5 s.
- `test_carts_roll_right_and_never_overlap`: every 0.01 s over 12 s, each cart moves right or stands, except three jumps from the right tunnel's middle to the left one's; the carts never overlap.
- `test_carts_stay_on_the_rails_between_the_arches`: always on the rail's top, between the arches' middles, inside the rails' ends.
- `test_a_cart_goes_back_only_while_both_shutters_are_down`: one jump per loop; both shutters down from 0.1 s before it to 0.1 s after, for both carts.
- `test_shutters_are_up_while_a_cart_crosses_their_arch`: every 5 ms, whenever a cart is part in and part out of an arch, its shutter is fully up; each shutter is also down at times.
- `test_shutters_are_down_while_a_cart_waits_hidden`: in every loop each cart stands in each tunnel with its shutter down for a while.
- `test_cart_wheels_turn_with_the_distance_rolled`: between stops, angle × radius = distance rolled.
- `test_carts_run_behind_the_conveyor_and_the_arches` (reads the generator's `build_parts()`): the layer order above, and each shutter clipped to its opening.
- `test_railway_rejects_broken_timing` (no time to go back, carts that overlap, a right arch the carts roll past; changes `railway_timing.py`'s settings) and `test_railway_rejects_two_carts_in_the_left_tunnel`: `ValueError`, nothing written.

### 8. Browser tests (`tests/ci/test_loading_screen_machine_browser.py`, 4 new tests, 8 runs on both pages; 1 extended)

Real DOM, stubbed engine; positions read in the gears `<svg>`'s units through `getScreenCTM()`.

- `test_loading_machine_renders` also checks that the rails, the tunnels, both shutters, both carts and a wheel are drawn and painted. No check removed.
- `test_carts_roll_right_and_go_back_unseen`: every 0.05 s over a loop, each cart moves right or stands, and goes back once, from the right tunnel's middle to the left one's, with both shutters down before and after.
- `test_a_cart_stops_under_the_conveyors_end_every_2_s`: cart 1 at 0, 0.5 and 4 s, cart 2 at 2 and 2.5 s, neither at 1.2 or 3.2 s.
- `test_shutters_are_up_while_a_cart_crosses_their_arch`: every 0.02 s over a loop, a shutter is fully up whenever a cart is part in, part out of its arch, and down at times while a cart waits inside.
- `test_no_cart_is_seen_outside_the_rails_between_the_arches`: every 0.1 s, each cart is on the rails, between the left arch's opening and the right one's.

---

## Design Decisions

- **Carts move faster than the belt.** The left tunnel can't stand under the conveyor (the arch is taller than the space under the belt), so a cart rolls 885 units in 1.8 s, peaking at about 770 units/s (about 220 px/s), while the belt runs at about 97. One cart every 2 s, with time for the shutters, leaves no slower option at this spacing.
- **The cart waits 0.8 s under the conveyor's end.** #1392 sets the crate's tip-in; this is the time it has. Changing `CART_LEAVE` moves the shutters and the jump with it, and the generator refuses a timing that breaks the rules.
- **Shutters are computed, not hand-timed.** They follow the arches' edges and the carts' rolls, so moving an arch or retiming a cart can't leave a shutter shut in a cart's way.
- **A step, not a fast slide, for the jump back.** Two stops a few milliseconds apart would draw the cart across the screen in between, and a paused frame could catch it.
- **The arches face the viewer.** A cart comes out from behind the left arch's pier and goes in behind the right one's; that is how a side view shows "into the tunnel". Dark inside, so a waiting cart shows only its grey details while its shutter is up.
- **The conveyor is drawn over the carts.** The carts pass behind its legs; the crates of #1392 will tip from the belt into the cart below it.
- **Out of scope:** the hopper, the crates and a crate tipping into a cart (#1392); the jaw spit (#1386); a cart driving off the screen.

**Behavior changes to expect:**

- All four presets: while the WASM loads, two carts take turns on the rails under the conveyor, in and out of two tunnels whose shutters roll up and down.
- The GPU warning modal, the loading progress and the hand-off to the game are unchanged. No JavaScript added.

---

## Verification

| State | Result |
|---|---|
| Local, generator tests (Python 3.13): `test_loading_machine.py` 41, `test_loading_machine_pump_conveyor.py` 22, `test_loading_machine_tear.py` 16, `test_loading_machine_railway.py` 17 | 96/96 (79 existing, 17 new runs) |
| Local, browser tests (Playwright, Chromium): `test_web_test_shell.py` 27, `test_loading_screen_machine_browser.py` 24, `test_loading_screen_tear_browser.py` 20 | 71/71 (63 existing, 8 new runs) |
| Local, the split alone (first commit) | Pages byte-identical; the same 142 test cases by name pass; `tests/ci/*.py` collects as CI's browser shard does |
| Local, drift check and player-page check (`tests/ci/test_player_shell.py`) | Pass |
| Local, all of `tests/ci` | The same 387 failures and errors as on `main` (missing `gdtoolkit`, and a read-only file test that fails as root); none in the loading-screen, shell or player-page tests |
| Local, `build_loading_machine.py --check` | Exit 0: both pages up to date |
| Local, Black and pyflakes on the script, its package and the test files | Clean |
| Rendered frames (Chromium, animations paused, 1280 × 720) | A 12 s loop every 0.1 s: carts take turns, stop under the conveyor's end, pass behind its legs and the arches' piers; shutters in step; wheels turn on their axles |
| CI | Not run yet: the branch is not pushed |

**Breaking the code on purpose** (local copy, undone after the run):

| Change | Fails |
|---|---|
| Jump 0.05 s after the cart is in the right tunnel, while its shutter is still up | `test_a_cart_goes_back_only_while_both_shutters_are_down`, `test_shutters_are_down_while_a_cart_waits_hidden`, and on both pages `test_carts_roll_right_and_go_back_unseen` and `test_shutters_are_up_while_a_cart_crosses_their_arch` |
| Cart stops at the right roller's centre, not the conveyor's end | `test_a_cart_stops_under_the_conveyors_end_every_2_s` (generator and both pages) |
| Right shutter comes down as the cart reaches its arch | `test_shutters_are_up_while_a_cart_crosses_their_arch` (generator and both pages) |
| Left shutter finishes rolling up 0.2 s after the cart starts rolling | `test_shutters_are_up_while_a_cart_crosses_their_arch` (generator and both pages) |
| Wheels turn backwards | `test_cart_wheels_turn_with_the_distance_rolled` |
| Cart 2 delayed a whole loop (both carts in step) | `test_cart_and_shutter_cycles_divide_12_s`, `test_carts_roll_right_and_never_overlap`, `test_a_cart_stops_under_the_conveyors_end_every_2_s` (generator and both pages) |

**Still to run by hand** (#1390's test matrix): the `Web` export in Chrome, Firefox and Safari, watching a few loops: the carts take turns, stop under the conveyor's end and leave through the tunnels; the shutters are in step; directions are right; no console errors. Then the itch.io page after the deploy from `main`.

---

## Review

No review yet: the PR is not opened.

---

## Known Limitations / Follow-ups

- **Firefox and Safari not checked yet.** The wheels turn inside a translated group about their own centre, and the shutters slide inside a clip path; both were checked in Chromium only.
- **No benchmark run on this PR.** As for #1397: the Performance Benchmark job runs only when GDScript or the benchmark's own files change.
- **The crate's tip-in time is a guess** (0.8 s) until #1392; the shutters and the jump follow if it changes.
- **Rest of #1382:** hopper and crates (#1392), then Godot's jaw spit (#1386).

---

## Reviewer's Guide

### File-Level Changes

| Change | Details | Files |
|---|---|---|
| Split (first commit). | <ul><li>Parts moved, unchanged, into one module each; the script keeps markers, check, assembly and command line.</li></ul> | `.github/scripts/build_loading_machine.py`, `.github/scripts/loading_machine/__init__.py`, `style.py`, `pump.py`, `conveyor.py`, `tear.py` |
| Test split (first commit). | <ul><li>Tests moved, unchanged, into one file per part; shared readers and fixtures.</li></ul> | `tests/ci/test_loading_machine.py`, `test_loading_machine_pump_conveyor.py`, `test_loading_machine_tear.py`, `test_web_test_shell.py`, `test_loading_screen_machine_browser.py`, `test_loading_screen_tear_browser.py`, `loading_machine_helpers.py`, `shell_helpers.py`, `conftest.py` |
| Railway timing. | <ul><li>The `ARCH_X`, `OPENING`, `RING`, `CART_*` and `SHUTTER_*` settings; `ease()`, `roll()`, `leaving()`, `coming()`, `rolling()`, `passing()`, `shutter_times()`, `shutter_open()`, `cart_jump()`, `cart_x()`, `check_carts()`.</li></ul> | `.github/scripts/loading_machine/railway_timing.py` |
| Railway drawing. | <ul><li>The `RAIL_*`, `SPRING_Y`, `DRUM`, `CART_H`, `WHEEL_*` and `MOTION_STEP` settings; `cart_stop()`, `cart_keyframes()`, `shutter_keyframes()`, `arch()`, `shutter()`, `cart()`, `railway()`.</li><li>Added to `build_css()` and `build_parts()` in the script.</li></ul> | `.github/scripts/loading_machine/railway.py`, `.github/scripts/build_loading_machine.py` |
| Generated blocks. | <ul><li>New CSS and SVG between the existing markers, identical in both pages.</li></ul> | `custom_shell.html`, `test_shell.html` |
| Guide. | <ul><li>What is on the screen; the railway's rules; 4 s and 2 s cycles and the jump; where the right arch ends.</li></ul> | `files/docs/Loading_Screen_Machine.md` |
| Generator tests. | <ul><li>12 tests: cycles, stops, stop under the conveyor's end, direction and overlap, rails, the jump, shutters, wheels, layers, refused timing.</li><li>`railway_part` and `railway_timing` fixtures.</li></ul> | `tests/ci/test_loading_machine_railway.py`, `tests/ci/conftest.py` |
| Browser tests. | <ul><li>4 tests on both pages: direction and jump, stop every 2 s, shutters, rails; railway parts added to `test_loading_machine_renders`.</li></ul> | `tests/ci/test_loading_screen_machine_browser.py` |

**Where to start:** review the two commits on their own. The split moves code without changing it: `--check` passes and the same tests run. Then, for the railway, `loading_machine/railway_timing.py` top to bottom (settings, then the rolls and the shutters' timing), then `loading_machine/railway.py` (drawing and keyframes). Run `python .github/scripts/build_loading_machine.py --check`: the HTML diff is only inside the marked blocks. Then `tests/ci/test_loading_machine_railway.py`, and the `# ---- carts and tunnels` section at the end of `tests/ci/test_loading_screen_machine_browser.py`.

### Assessment against linked issues

| Issue | Objective | Addressed | Explanation |
|---|---|---|---|
| <https://github.com/ikostan/SkyLockAssault/issues/1390> | Two carts take turns: out of the left tunnel, a stop under the conveyor's end every 2 s, into the right tunnel | ✅ | Key Changes 2; generator and browser tests. The by-hand browser check is still open. |
| <https://github.com/ikostan/SkyLockAssault/issues/1390> | Each shutter opens before a cart reaches its arch and closes after it; no cart appears or vanishes in view | ✅ | Key Changes 3–4; shutter, jump and rails tests in Python and in the browser. |
| <https://github.com/ikostan/SkyLockAssault/issues/1390> | The whole scene loops every 12 s with no jump | ✅ | 4 s and 2 s cycles; `test_cart_and_shutter_cycles_divide_12_s`. |
| <https://github.com/ikostan/SkyLockAssault/issues/1390> | Drift check, player-page check and `--check` pass | ✅ | Locally. |
| <https://github.com/ikostan/SkyLockAssault/issues/1390> | All GUT, gdUnit4, Playwright, and lint jobs pass, with no test cases removed | ⏳ | No test case removed; Playwright and pytest pass locally. CI not run yet. |
| <https://github.com/ikostan/SkyLockAssault/issues/1390> | The PR's milestone note is added under `files/docs/milestones/` | ✅ | This note. |

---

## Contributors

### Human contribution (@ikostan)

- **Planning**
  - Came up with the machine (#1382) and split #1384 before more work was done: #1384 narrowed to the conveyor and drive belt, this task for the carts, rails, tunnels and shutters, and #1392 for the hopper and crates, all kept in Milestone 27.5.
  - Approved #1390's scope, test matrix and acceptance criteria: two carts on a 4 s cycle, a stop every 2 s, roll-up shutters, no cart appearing or vanishing in view, the 12 s loop.
  - Attached the planned pictures of the right side and of this task's parts to the issue by hand.
- **Decisions**
  - Approved the look: arches with keystones, dark inside and with no wall around them; kept a cart driving off the screen out of scope.
  - Put the carts' timing in this task, before any crate depends on it.
- **Review triage**
  - Caught that the generator and its tests had grown past 1000 lines per file and had them split before the railway went in.
- **Coordination**
  - Asked for this task after #1384 and #1385 were merged, and controls the push, the PR, review, CI and the merge.

### Bots / AI contributions

- **@claude (Opus 5.5)**: the railway in the generator, the split into files under 1000 lines, the tests and the guide.
