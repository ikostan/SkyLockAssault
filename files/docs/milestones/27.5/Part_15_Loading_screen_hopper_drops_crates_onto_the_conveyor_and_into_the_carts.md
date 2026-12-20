<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# Loading screen: hopper drops crates onto the conveyor and into the carts

## PR Summary

**Title:** Add loading-screen hopper and crates  
**PR:** _(to be added when the PR is opened)_  
**Branch:** `loading-screen-hopper-drops-crates-onto-the-conveyor-and-into-the-carts` → `main`  
**Author:** @ikostan  
**Resolves:**

- [#1392 – [TASK] Loading screen: hopper drops crates onto the conveyor and into the carts](https://github.com/ikostan/SkyLockAssault/issues/1392)

**Milestone:** Milestone 27.5: Separate test-only web code from production builds  
**Labels:** `web`, `GUI`

### Purpose

A sub-task of the #1382 epic, split from #1384. After #1384 and #1390 a conveyor ran under gear 5 and a cart stopped under its end every 2 s, but both ran empty.

This PR adds, through the generator, a hopper on a post over the start of the belt, right of gear 5. Every 2 s the gate under it swings open and a crate falls onto the belt, rides it to the right roller, rolls over the roller with the belt and drops into the cart standing under the conveyor's end; the cart takes it into the right tunnel. Each crate's run, hopper to cart, is one gear turn (6 s), so three crates are on their way at once, one per cart. No crate appears or vanishes in view.

| Preset | Page | Before | After |
|---|---|---|---|
| `Web` (players) | `custom_shell.html` | Gears, pump, conveyor and drive belt, carts and tunnels, oil tear; the belt and the carts run empty | A hopper over the belt's start; a crate every 2 s rides the belt and drops into a cart, which carries it into the right tunnel |
| `Web_benchmark` | `custom_shell.html` | Same as `Web` | Same as `Web` |
| `Web_test` | `test_shell.html` | Same as `Web` | Same as `Web`: the generated blocks are identical in both pages |
| `Web_thread_off` | `test_shell.html` | Same as `Web_test` | Same as `Web_test` |

---

## Key Changes

### 1. Hopper, stand and gate (`loading_machine/crates.py`, `hopper()`)

- **Hopper:** a black bin with an open top and a lip (for #1386, which fills it from the top), `#3d3d3d` bands and rivets, a funnel and a short spout; the outlet is centred at x = 1290 (`HOPPER_X`), clear right of gear 5 (which ends at x ≈ 1199), and the top of the bin is at y = 465.
- **Stand:** a post right of the hopper (x = 1420, `POST_X`) with an arm and a brace, standing on the conveyor's base; it is drawn behind the crates, the conveyor and the carts.
- **Gate:** a flap under the outlet, 110 units above the belt's top face (`DROP`), hinged at the outlet's left edge with a `#3d3d3d` hinge pin. It swings down a quarter turn in 0.2 s (`GATE_SWING`, from rest to rest) to open and back up to shut, once per crate, on a 2 s cycle.

### 2. One crate's run (`run_times()`, `crate_at()`, `crate_page()`)

A crate is a black square, 48 units (`CRATE_HALF` 24), with a `#3d3d3d` frame and cross brace that look the same turned a quarter. Its run, in seconds from when it lands in a cart:

- 0–0.05 s: stays in the cart, over the crate drawn there (`HANDOVER`, below), then goes back into the hopper, out of sight;
- 0.05–0.34 s: waits on the gate, hidden by the hopper's front;
- 0.34–0.54 s: the gate swings open;
- 0.54–0.91 s: falls straight down onto the belt, speeding up (`GRAVITY`, 1600 units/s²);
- 0.91–5.04 s: rides the belt to the right roller at the belt's speed (96.55 units/s, gear 5's tip speed);
- 5.04–5.80 s: rolls a quarter turn round the right roller with the belt, its face on the belt;
- 5.80–6.00 s: drops straight down into the cart and lands 0.3 s after the cart has stopped (`CRATE_LAND`), sticking out 22 units over the rim (`CRATE_STICK`).

Crate 1 lands in cart 1 at 0.3 s; crates 2 and 3 run 2 s and 4 s behind it (`animation-delay` −4 s and −2 s on the 6 s cycle), so a crate lands in a cart every 2 s, as a cart stops every 2 s (#1390).

### 3. A crate in a cart (`cart_crate()`, `cart_load_keyframes()`; `cart()` in `railway.py`)

- Each cart is drawn with a crate in it, behind its body, so only the part over the rim shows. It shows from the landing (0.3 s into the cart's loop) until the cart goes back to the left tunnel unseen (`cart_jump()`, #1390), and moves with the cart; cart 2's has cart 2's delay.
- At the landing the falling crate is exactly where the cart's crate is drawn, turned a quarter (which looks the same), and stays there 0.05 s over it before it steps back into the hopper (`steps(1, start)`). The overlap means no frame shows neither crate.
- `railway.cart()` and `railway()` take an optional `cargo` (the SVG drawn in each cart); the carts' timing and drawing are otherwise unchanged.

### 4. The generator refuses broken crates (`check_crates()`, `gate_clear()`, `rim_time()`)

Before anything is written: one crate leaves the hopper per cart; the crates' cycle divides 12 s; the run fits in it with at least 0.1 s left to wait in the hopper; a crate dips below a cart's rim only once the cart stands under the conveyor's end, and lands at least 0.2 s before the cart leaves; it fits in the cart and below a shut shutter's top; and, every 5 ms over a run, no crate runs into the gate, touches gear 5 or cuts into the belt round the right roller (polygon overlap and distance checks, `overlap()` and `distance_to_polygon()`). The gate shuts only once the crate it dropped is out of its reach (`gate_clear()`, 1.21 s into the run) and before the next crate waits on it.

### 5. Loops and layers (`build_loading_machine.py`)

- Crates: the gears' 6 s (`.machine .anim`); gate: `.machine .anim.gate { animation-duration: 2s; }`; a cart's crate: the carts' 4 s. All divide 12 s, so the scene still loops every 12 s.
- Drawn in this order: pump; the tunnels' insides and the rails; the hopper's stand; the crates; the carts (each with its crate); shutters and arches; the hopper and its gate; the conveyor and drive belt; the tear. The crates ride in front of the stand, come out of the hopper from behind its front and drop behind a cart's body into it.

### 6. Shared test readers (`tests/ci/loading_machine_helpers.py`)

- `animation_duration()`, `keyframe_track()`, `track_at()` and the `TRANSLATE`, `ROTATE` and `JUMP` patterns moved there from `test_loading_machine_railway.py` (where they were private), unchanged, so the crate tests read keyframes the same way. The railway tests now import them; none of their cases changed.
- `test_carts_run_behind_the_conveyor_and_the_arches` now expects the three new layers (`hopper-stand`, `crates`, `hopper`) in the order above; its other checks are unchanged.

### 7. Guide (`files/docs/Loading_Screen_Machine.md`)

- "What is on the screen" adds the hopper and crates; the module and test lists add `crates.py` and the two test files; "Rules the generator keeps" adds the crates' rules; "Adding a part" adds handing a part over with an overlap; "Size" says where the hopper's top is.

### 8. Generator tests (`tests/ci/test_loading_machine_crates.py`, 16 tests, 28 runs)

They read the written page, not the generator's constants, except where noted.

- `test_both_pages_are_up_to_date_with_the_crates`: `--check` passes; both pages carry the same hopper and crates.
- `test_crates_run_one_gear_turn_2_s_apart`: crates on 6 s, three 2 s apart; gate on 2 s; cart 2's crate delayed like cart 2.
- `test_crate_stops_run_forward_within_0_and_100_percent` (`crate-run`, `hopper-gate`, `cart-load`).
- `test_a_crate_leaves_the_hopper_every_2_s_through_the_open_gate`: each crate comes out twice in 12 s, the three 2 s apart; the gate is fully open whenever a crate passes it; it shuts.
- `test_crates_only_move_right_or_down_except_one_jump_back_per_run`: every 0.01 s over 12 s; each jump goes from the cart's spot to the hopper.
- `test_a_crate_rides_the_belt_at_the_belts_speed`: on the belt's top face, at the belt's speed (read from `belt-run`).
- `test_a_crate_rolls_over_the_right_roller_on_the_belt`: centre on the roller's outer face plus half a crate, turned with it.
- `test_a_crate_drops_into_a_cart_standing_under_the_conveyors_end`: every 5 ms, a crate dips below the rim only over a standing cart.
- `test_a_cart_carries_its_crate_right_until_it_goes_back_unseen`: a cart's crate shows three times in 12 s, each from standing under the conveyor's end with a landed crate there (and 0.02 s later), and the cart never moves left while it shows.
- `test_a_crate_looks_the_same_turned_a_quarter`: the crate's shape is the same turned 90°.
- `test_crates_reject_broken_timing_or_layout` (7 cases: a ride too long for 6 s, a landing as the cart leaves, a cycle that breaks the loop, a crate through gear 5, a gate in the crate's way, a gate still open for the next crate, a crate over the shutter), `test_crates_reject_a_crate_cutting_into_the_belt`, `test_crates_reject_a_crate_per_turn_other_than_one_per_cart`, `test_broken_crates_leave_both_pages_untouched` (change `crates.py`'s settings): `ValueError`, nothing written.
- `test_overlap_measures_how_deep_two_shapes_cross` (3) and `test_distance_to_polygon` (3): the geometry the checks rely on.

### 9. Browser tests (`tests/ci/test_loading_screen_crates_browser.py`, 4 tests, 8 runs on both pages)

Real DOM, stubbed engine; positions read in the gears `<svg>`'s units through `getScreenCTM()`.

- `test_hopper_and_crates_render`: hopper, bin, gate, stand, three crates and a loaded cart's crate drawn, painted and inside a 1280 × 720 window.
- `test_a_crate_drops_from_the_gate_and_rides_the_belt_right`: every 0.02 s over 6 s, each crate falls straight down under the outlet with the gate open, then rides right at the belt's speed.
- `test_a_loaded_cart_moves_right_into_the_right_tunnel`: while a cart's crate shows the cart never moves left; it is unloaded only in the right tunnel with its shutter down.
- `test_no_crate_is_seen_outside_the_hopper_belt_a_cart_or_a_tunnel`: every 0.02 s over 6 s, each crate is in the hopper, falling under the gate, on the belt, rolling round the right roller or dropping into a standing cart; each of those is seen.

---

## Design Decisions

- **Part of each 6 s run is spent waiting in the hopper (about 0.3 s).** #1392 asked for the drop, ride and tip to take exactly 6 s. With the belt at gear 5's tip speed (96.55 units/s) and the hopper clear of gear 5, the ride alone is about 4.1 s, and the rest would need a fall of 300–1000 units or a hopper over gear 5. The cycle stays 6 s, one crate every 2 s, three on their way; the waiting is out of sight, as the issue's diagram's first state ("In the hopper").
- **The crate rolls over the roller instead of flying off.** The belt is slow, so a crate would not leave it at the top: it turns with the belt a quarter turn, its face on the belt, and drops straight down from the belt's side. That never cuts into the belt and lands it with its left face over the cart's centre line, inside the cart.
- **Hand-over with an overlap.** Landing and stepping back on the same instant could show neither crate on that frame; a first draft did, in a paused-frame check at the landing. The falling crate now stays 0.05 s over the cart's crate.
- **A crate that looks the same turned 90°**, so the quarter-turned crate and the upright one in the cart are the same picture.
- **The gate shuts only once the crate is out of its reach**, computed, not hand-timed; moving the hopper or the drop moves it too.
- **The carts are unchanged.** The crates are timed against `railway_timing.py`; `railway.py` only gained the `cargo` it draws in each cart.
- **Out of scope:** filling the hopper from the top (#1386); the carts' timing (#1390); the oil tear (#1385).

**Behavior changes to expect:**

- All four presets: while the WASM loads, crates drop from the hopper onto the belt every 2 s, ride it and drop into the carts, which take them into the right tunnel.
- The GPU warning modal, the loading progress and the hand-off to the game are unchanged. No JavaScript added.

---

## Verification

| State | Result |
|---|---|
| Local, generator tests (Python 3.13): `test_loading_machine.py`, `test_loading_machine_pump_conveyor.py`, `test_loading_machine_tear.py`, `test_loading_machine_railway.py`, `test_loading_machine_crates.py` | All pass (28 new runs) |
| Local, browser tests (Playwright, Chromium): `test_web_test_shell.py`, `test_loading_screen_machine_browser.py`, `test_loading_screen_tear_browser.py`, `test_loading_screen_crates_browser.py` | All pass (8 new runs) |
| Local, the above with the drift check and player-page check (`tests/ci/test_player_shell.py`) | 233/233 |
| Local, `tests/ci` collected against `main` | No test case removed; 36 added |
| Local, `build_loading_machine.py --check` | Exit 0: both pages up to date |
| Local, Black, isort, flake8 (88 characters, code and docstrings), pyflakes and pylint on every Python file in the change | Clean (pylint 10.00/10) |
| Local, file sizes | Largest file in the change 702 lines (`crates.py`) |
| Rendered frames (Chromium, animations paused, 1280 × 720, 4× zoom) | Gate opens, crate falls out and lands on the belt, rides, rolls over the roller and drops behind the cart's front into it; the cart carries it into the right tunnel; at the landing (2.299–2.351 s) exactly one crate shows in the cart |
| CI | _(pending: to be filled when the PR's checks have run)_ |
| Performance Benchmark (Desktop and Web) | _(pending)_ |

**Breaking the code on purpose** (local copy, undone after the run):

| Change | Fails |
|---|---|
| No hand-over overlap (`HANDOVER = 0`) | `test_crates_only_move_right_or_down_except_one_jump_back_per_run`, `test_a_cart_carries_its_crate_right_until_it_goes_back_unseen` |
| Gate never opens | The generator refuses ("crate 1 runs into the gate"), so `test_both_pages_are_up_to_date_with_the_crates` fails |
| Crates 2 and 3 in step | `test_crates_run_one_gear_turn_2_s_apart`, `test_a_crate_leaves_the_hopper_every_2_s_through_the_open_gate`, `test_a_cart_carries_its_crate_right_until_it_goes_back_unseen` |
| Cart 2's crate not delayed with cart 2 | `test_crates_run_one_gear_turn_2_s_apart`, `test_a_cart_carries_its_crate_right_until_it_goes_back_unseen`, and on both pages `test_a_loaded_cart_moves_right_into_the_right_tunnel` |
| A cart's crate still showing after the cart goes back | `test_a_cart_carries_its_crate_right_until_it_goes_back_unseen`, and on both pages `test_a_loaded_cart_moves_right_into_the_right_tunnel` |
| Ride timed 2% slower than the belt | `test_a_crate_rides_the_belt_at_the_belts_speed`, and on both pages `test_a_crate_drops_from_the_gate_and_rides_the_belt_right` |
| Ride timed 5% slower than the belt | The generator refuses ("a crate's run needs 5.93 s") |

**Still to run by hand** (#1392's test matrix): the `Web` export in Chrome, Firefox and Safari, watching a few loops: the crate drops, rides and drops into a cart; crates and carts are in step; directions are right; no console errors. Then the itch.io page after the deploy from `main`.

---

## Review

_(to be filled once the PR has been reviewed)_

---

## Known Limitations / Follow-ups

- **#1392's text says the drop, ride and tip take exactly 6 s;** here they take about 5.7 s and the crate waits the rest in the hopper (Design Decisions). The issue could be updated to match.
- **Firefox and Safari not checked yet.** The gate turns about its hinge and the crates turn about their centres inside translated groups; checked in Chromium only.
- **Web benchmark not run yet.** As on #1430, the benchmark measures the game after `#loading` is hidden, so the machine should not show in it.
- **Rest of #1382:** Godot's jaw spits crates into this hopper from the top (#1386).

---

## Reviewer's Guide

### File-Level Changes

| Change | Details | Files |
|---|---|---|
| Hopper and crates. | <ul><li>Layout and clock settings; `spin()`, `on_roller()`, `drop_off()`, `run_times()`, `crate_at()`, `crate_page()`, `gate_clear()`, `gate_angle()`; shapes and checks (`crate_corners()`, `gate_corners()`, `overlap()`, `distance_to_polygon()`, `rim_time()`, `check_crates()`); keyframes and SVG (`crate_keyframes()`, `gate_keyframes()`, `cart_load_keyframes()`, `crate_shape()`, `cart_crate()`, `hopper()`, `crates()`).</li></ul> | `.github/scripts/loading_machine/crates.py` |
| A crate in each cart. | <ul><li>`cart()` and `railway()` take `cargo`, drawn in the cart before its body.</li></ul> | `.github/scripts/loading_machine/railway.py` |
| Generator. | <ul><li>Crates' CSS in `build_css()`; stand, crates and hopper in `build_parts()`, in the layer order above.</li></ul> | `.github/scripts/build_loading_machine.py` |
| Generated blocks. | <ul><li>New CSS and SVG between the existing markers, identical in both pages.</li></ul> | `custom_shell.html`, `test_shell.html` |
| Guide. | <ul><li>Hopper and crates on the screen, their rules, the hand-over, the hopper's top.</li></ul> | `files/docs/Loading_Screen_Machine.md` |
| Generator tests. | <ul><li>16 tests (28 runs); `crates_part` fixture.</li></ul> | `tests/ci/test_loading_machine_crates.py`, `tests/ci/conftest.py` |
| Browser tests. | <ul><li>4 tests on both pages.</li></ul> | `tests/ci/test_loading_screen_crates_browser.py` |
| Shared readers. | <ul><li>Keyframe readers moved from the railway tests; the layer test expects the new layers.</li></ul> | `tests/ci/loading_machine_helpers.py`, `tests/ci/test_loading_machine_railway.py` |

**Where to start:** `loading_machine/crates.py` top to bottom: the layout and clock settings, then the run (`run_times()` and `crate_at()`), then the gate and the checks, then the CSS and SVG. Then `build_parts()` for the layers, and the two test files.

### Assessment against linked issues

| Issue | Objective | Addressed | Explanation |
|---|---|---|---|
| <https://github.com/ikostan/SkyLockAssault/issues/1392> | Every 2 s the gate opens and a crate drops onto the belt, rides it and tips into a waiting cart | ✅ | Key Changes 1–3; generator and browser tests. The by-hand browser check is still open. |
| <https://github.com/ikostan/SkyLockAssault/issues/1392> | Crates come out of the hopper and end in a cart that takes them into the right tunnel; no crate appears or vanishes in view | ✅ | Key Changes 3; `test_no_crate_is_seen_outside_the_hopper_belt_a_cart_or_a_tunnel`, `test_a_loaded_cart_moves_right_into_the_right_tunnel`, the hand-over test. |
| <https://github.com/ikostan/SkyLockAssault/issues/1392> | The whole scene loops every 12 s with no jump | ✅ | 6 s, 4 s and 2 s cycles; `test_crates_run_one_gear_turn_2_s_apart`. |
| <https://github.com/ikostan/SkyLockAssault/issues/1392> | Drift check, player-page check and `--check` pass | ✅ | Locally; CI pending. |
| <https://github.com/ikostan/SkyLockAssault/issues/1392> | All GUT, gdUnit4, Playwright, and lint jobs pass, with no test cases removed | ⏳ | Playwright and Python lint pass locally, no test case removed; CI pending. |
| <https://github.com/ikostan/SkyLockAssault/issues/1392> | No file in the change is over 1000 lines | ✅ | The largest is 702 lines. |
| <https://github.com/ikostan/SkyLockAssault/issues/1392> | The PR's milestone note is added under `files/docs/milestones/` | ✅ | This note. |

---

## Contributors

### Human contribution (@ikostan)

- **Planning**
  - Came up with the machine (#1382) and split #1384 before more work was done, which gave this task its own issue for the hopper and crates, kept in Milestone 27.5 despite its 7-issue limit.
  - Approved #1392's scope, test matrix and acceptance criteria: a crate every 2 s, three on their way at once, no crate appearing or vanishing in view, the 12 s loop, a part module of its own.
  - Attached the planned pictures of the right side and of this task's parts to the issue by hand.
- **Decisions**
  - Put the carts' timing in #1390, before any crate depended on it, which this task is timed against.
  - Kept filling the hopper from the top for #1386.
- **Review triage and testing**
  - _(to be filled as the PR is reviewed and checked by hand)_
- **Coordination**
  - Started this task after #1390 and #1385 were merged.
  - Controls the pushes, review, CI and the merge.

### Bots / AI contributions

