<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# Loading screen: oil tear from Godot's eye onto gear 1

## PR Summary

**Title:** Loading screen: oil tear from Godot's eye onto gear 1  
**PR:** [#1397](https://github.com/ikostan/SkyLockAssault/pull/1397)  
**Branch:** `loading-screen-oil-tear-from-godots-eye-onto-gear-1` → `main`  
**Author:** @ikostan  
**Resolves:**

- [#1385 – [TASK] Loading screen: oil tear from Godot's eye onto gear 1](https://github.com/ikostan/SkyLockAssault/issues/1385)
- [#1396 – [TASK] Loading screen: more steam from the pump, a cloud of six puffs per stroke](https://github.com/ikostan/SkyLockAssault/issues/1396)

**Milestone:** Milestone 27.5: Separate test-only web code from production builds  
**Labels:** `web`, `GUI`, `TASK`

### Purpose

Sub-task 3 of the #1382 epic. After #1383 and #1384 the Godot logo sat above the loading-screen machine but took no part in it.

This PR adds, through the generator, a drop of oil that Godot "cries" every 12 s: it forms on the grey ring of the logo's right eye, at 7 o'clock, runs down the cheek, hangs at the face's lower edge, falls onto gear 1 and splashes. The logo itself is not changed; the tear is drawn over it.

| Preset | Page | Before | After |
|---|---|---|---|
| `Web` (players) | `custom_shell.html` | Gears, pump, conveyor and drive belt; the logo takes no part | Same, plus the oil tear every 12 s |
| `Web_benchmark` | `custom_shell.html` | Same as `Web` | Same as `Web` |
| `Web_test` | `test_shell.html` | Same as `Web` | Same as `Web`: the generated blocks are identical in both pages |
| `Web_thread_off` | `test_shell.html` | Same as `Web_test` | Same as `Web_test` |

---

## Key Changes

### 1. Oil tear (`.github/scripts/build_loading_machine.py`, `tear()`)

- **Where:** three points in the gears `<svg>`'s units: forms at (−24, −610), half way across the right eye's grey ring at 7 o'clock; drips at (204, −296), the face's lower edge above gear 1; lands at (204, 150), on top of gear 1. The drip and landing points are #1385's; the start is not (see Design Decisions). The script states how they were measured and why the two `<svg>`s must keep their sizes (`TEAR_EYE`, `TEAR_DRIP`, `TEAR_LAND`).
- **Drop:** black, 56 × 90 units (about 16 × 26 px), the path from #1385, with a 4-unit `#3d3d3d` outline and an `#3d3d3d` shine at (−11, 7), radii 5.5 × 10, so it shows on the black face.
- **Timeline** (12 s cycle, `TEAR_PERIOD`): grows 0–0.8 s, hanging from its tip on the eye's ring; runs down the cheek 1.2–2.6 s, speeding up, along a slight curve; hangs and stretches 2.6–2.9 s; falls onto gear 1 2.9–3.35 s, speeding up; flattens and vanishes in 0.06 s. Then nothing until the next tear.
- **Splash:** at 3.35 s five black droplets with 4-unit grey outlines (radius 11, 10, 10, 11, 8) burst out to (−80, −55), (−35, −100), (30, −105), (80, −65) and (105, −15) from the landing spot and fade in 0.55 s.
- `transform: translate() scale()` and `opacity` only, as the generator's rules require. Drawn as the machine's last layer, over the face and the gears.

### 2. The drop hangs from its tip

- `TEAR_EYE` is where the drop's tip sits while it forms; the drop grows downwards from it, so it sits lower than a drop centred there. The drop is scaled about its origin, 48 units below its tip (`TEAR_TIP`, where its path starts), so each keyframe that must keep the tip still puts the origin `TEAR_TIP` × the y scale below the tip (`hung()` in `tear()`). Between two such stops the origin and the scale both change linearly, so the tip stays still in between too.
- The same holds while the drop hangs at the face's edge and stretches (2.6–2.9 s): its tip stays at the edge. Before, the origin was moved 8 units down there, and the tip rose about 6 units.

### 3. More steam from the pump

- Outside #1385's scope (the pump is #1383), added at @ikostan's request in this PR. Four more puffs (`STEAM`, class `pump-steam`) beside the first two, started 0.7–1.75 s earlier in the stroke, so each stroke puts out a cloud of six. They use the first two puffs' `pump-puff` keyframes; the first two are unchanged, so `test_pump_steam_appears_late_and_clears_for_next_turn` still checks them as before.

### 4. The logo no longer shrinks in a short window

- `#loading` is a flex column. In a window shorter than about 700 px it squeezed the logo `<svg>` (322 px high instead of 414 at 600 px; the drawing shrinks with it) but not the gears `<svg>`, so the drop, placed in the gears' units, formed between the eyes. @ikostan found this in his own browser window; every render and test here had used 1280 × 720, where nothing is squeezed.
- The generated CSS now sets `#loading > svg { flex-shrink: 0; }`. Both pictures keep their size, and a short window cuts off the bottom of the machine instead, as #1382 already describes.
- **Only the bottom, never the top** (CodeRabbit on #1397). With `flex-shrink: 0` and the page's `justify-content: center`, a short window cut off both ends (the logo's top 41 px at 600 px, 91 px at 500 px), and the page's `overflow: hidden` kept the top out of reach. The generated CSS now overrides it: `#loading { justify-content: flex-start; }` and auto margins above the first and below the last child. Auto margins share out free space but never go below 0, so the content is centred when it fits and starts at `#loading`'s 5 px padding when it doesn't. `justify-content: safe center` would do the same, but needs Chrome/Edge 115+ and the README supports 90+. In windows that fit (900 and 720 px) the content sits exactly where it did before.

### 5. A 12 s part in a 6 s machine

- Every other part uses the shared `.machine .anim` duration (6 s). The tear's parts carry an extra `tear` class, and `.machine .anim.tear { animation-duration: 12s; }` overrides it.

### 6. Guide (`files/docs/Loading_Screen_Machine.md`)

- "What is on the screen" lists the tear and the pump's steam cloud; "Adding a part" explains a part with a longer cycle; "Size" names the tear's points, the tests that guard the sizes, and why neither `<svg>` may shrink.

### 7. Generator tests (`tests/ci/test_loading_machine.py`, 10 new tests)

They read the written page, not the generator's constants, except where noted.

- `test_oil_tear_cycle_divides_12_s`: 12 s, a whole number of gear turns; all 6 tear parts carry `anim tear`.
- `test_oil_tear_follows_its_timeline`: place and stretch at 0, 0.8, 1.2, 2.6, 2.9, 3.35 and 3.41 s.
- `test_oil_tear_tip_stays_still_before_it_drops` (forming under the eye; hanging from the face): the tip's place at every stop of those phases.
- `test_oil_tear_tip_is_the_drop_path_start` (reads the generator): `TEAR_TIP` is where the drop's path starts.
- `test_pump_puts_out_a_steam_cloud`: six puffs at the chimney, four with different start times within the turn.
- `test_oil_tear_stops_are_in_order_and_speed_up`: stops in order from 0% to 100%; ease-in on the run and the fall.
- `test_oil_tear_lands_on_gear_1`: the landing spot is inside gear 1's tip circle, on its top half, straight below the drip point.
- `test_oil_tear_drop_hides_between_tears`: opacity 0 after the landing, size 0 at both ends of the cycle.
- `test_oil_tear_splash_bursts_when_the_drop_lands`: 5 droplets, their radii and outline, burst at 3.35 s, gone 0.55 s later, at most 110 units out, upwards.
- `test_oil_tear_is_black_and_drawn_last` (reads `build_parts()`): the machine's top layer, the drop over its splash, black with the grey outline and shine.

### 8. Browser tests (`tests/ci/test_web_test_shell.py`, 3 new tests × 2 pages)

- `test_oil_tear_follows_the_face_onto_gear_1`, real DOM, stubbed engine, 1280 × 720:
  - the logo is 1024 × 414 and the gears `<svg>` 829 px wide (attributes and boxes), so a size change fails here instead of making the drop miss;
  - at 0.5 s the drop's tip is on the right eye's grey ring (off the pupil and off the face, read with `isPointInFill()`), at 7 o'clock (± 30 minutes), with the drop below it; at 0.1, 0.3, 0.8 and 1.15 s the tip is in the same place (± 0.3 px);
  - at 2.7 s its top is on the face and just below it is not, read from the logo's own paths with `isPointInFill()`;
  - at 3.3 s it is falling over gear 1; at 3.35 s it is inside gear 1's tip circle;
  - at 3.5 s the 5 droplets show; at 4, 6, 9 and 11.99 s neither the drop nor a droplet is seen (the existing `PAINTED` check).
- `test_pump_steam_cloud_follows_the_stroke`: six puffs; none seen at 1 s, at least four at 3 s, none just before the turn ends.
- `test_oil_tear_stays_on_the_eye_in_a_short_window`, at 1280 × 650, 600 and 500: the logo keeps 1024 × 414, its top is at `#loading`'s padding (5 px) and only the bottom is cut off, and the drop still forms at 7 o'clock on the right eye's ring. Without `flex-shrink: 0`, or with `justify-content: center` back, it fails at all three heights.
- `test_loading_screen_is_centred_when_it_fits`, at 1080, 900 and 720: the space above the logo equals the space below the gears.
- The drop's place is read from its own origin (`getScreenCTM()`), the point the generator moves, not from its box, which changes as it stretches. The eye check is shared by both tests (`_assert_tear_starts_on_the_right_eye()`).

---

## Design Decisions

- **The tear starts at 7 o'clock on the right eye's ring, not at #1385's (55, −585).** At #1385's point the drop formed below the ring, at about 5 o'clock. @ikostan asked for it to appear in the eye, at a clock position read like a watch, and chose 7 o'clock after trying 8. The point is half way across the grey ring on that line, mapped to the gears `<svg>`'s units like the other points. The path down the cheek still ends at #1385's drip point.
- **Black drop, not the grey of the first draft.** As in #1385: it is oil. The grey outline and shine keep it visible on the black face; over the grey background it shows solid black.
- **One `@keyframes` rule per droplet.** The prototype used CSS variables in the separate `translate` property; a variable per droplet in `transform` would work too, but five plain rules are easier to read and test.
- **The prototype's easing kept.** The ease-in curve (`cubic-bezier(0.55, 0, 1, 0.45)`) ends at full speed, so the drop covers its last 25 px in the last 0.01 s before it lands. That is what the approved GIFs show; the browser test takes the landing at 3.35 s for that reason.
- **No oil smear on the gear.** Dropped in #1385 (its fade-out looked like the animation resetting).
- **Out of scope (#1385):** any change to the gears after the drop lands; changing the logo; a window-sized machine. The jaw spit (#1386) is timed around this tear.

**Behavior changes to expect:**

- All four presets: every 12 s an oil drop runs from Godot's right eye onto gear 1 and splashes while the WASM loads. The GPU warning modal, the loading progress and the hand-off to the game are unchanged. No JavaScript added.

---

## Verification

| State | Result |
|---|---|
| Local, `tests/ci/test_loading_machine.py` (Python 3.13) | 73/73 (62 existing, 11 new runs) |
| Local, `tests/ci/test_web_test_shell.py` (Playwright, Chromium) | 57/57 (41 existing, 16 new runs) |
| Local, drift check and player-page check (`tests/ci/test_player_shell.py`) | Pass |
| Local, all of `tests/ci` | The same 387 failures and errors as on `main` (missing `gdtoolkit`, and a read-only file test that fails as root); none in the loading-screen, shell or player-page tests |
| Local, `build_loading_machine.py --check` | Exit 0: both pages up to date |
| Local, Black on the script and the two test files | Clean |
| Rendered frames (Chromium, animations paused) | Drop on the right eye's ring at 7 o'clock at 0.5 s, on the cheek, hanging at the face's edge, falling onto gear 1; splash at 3.4 s |
| CI | See #1397 |

**Breaking the code on purpose** (local copy, undone after the run):

| Change | Fails |
|---|---|
| Landing spot moved to (204, 60), above gear 1 | `test_oil_tear_follows_its_timeline`, `test_oil_tear_lands_on_gear_1`, `test_oil_tear_splash_bursts_when_the_drop_lands`, and the browser test on both pages |
| Start moved to (120, −585), off the eye | `test_oil_tear_follows_its_timeline`, and the browser test on both pages |
| Start put back at #1385's (55, −585), below the ring | The browser test on both pages ("on the grey ring") |
| Drop's origin left half way to the tip-held place at 0.8 s (the tip drifts while it grows) | `test_oil_tear_follows_its_timeline`, `test_oil_tear_tip_stays_still_before_it_drops[forming-under-the-eye]`, the tear's browser tests on both pages |
| Two of the four extra steam puffs removed | `test_pump_puts_out_a_steam_cloud`, `test_pump_steam_cloud_follows_the_stroke` on both pages |
| `flex-shrink: 0` removed | `test_oil_tear_stays_on_the_eye_in_a_short_window` at 650, 600 and 500 px on both pages |
| Back to `justify-content: center` (no `flex-start`, no auto margins) | `test_oil_tear_stays_on_the_eye_in_a_short_window` at all three heights on both pages |
| `flex-start` without the auto margins | `test_loading_screen_is_centred_when_it_fits` at all three heights on both pages |
| Drip point moved up to (204, −360), mid-face | `test_oil_tear_follows_its_timeline`, and the browser test on both pages |
| Splash droplets never fade (`opacity: 1` at the end) | `test_oil_tear_splash_bursts_when_the_drop_lands`, and the browser test on both pages |
| Gears `<svg>` 800 px wide | `test_gears_svg_has_the_fixed_size`, `test_check_reports_all_stale_pages_without_writing`, `test_loading_machine_renders` and the tear's browser test on both pages |

**Still to run by hand** (#1385 test matrix): the `Web` export in Chrome, Firefox and Safari: the drop starts under the eye, stays on the face, drips from its edge and lands on gear 1; the splash shows; nothing else changes; no console errors. Then the itch.io page after the deploy from `main`. The web benchmark has not run on this branch.

---

## Review

- **CodeRabbit** (Minor, functional correctness): in a window shorter than the loading content, `justify-content: center` with `flex-shrink: 0` clipped the top as well as the bottom, out of reach under `overflow: hidden`, contradicting the guide. Fixed with auto margins (Key Changes 4); `test_oil_tear_stays_on_the_eye_in_a_short_window` now checks the top, and `test_loading_screen_is_centred_when_it_fits` was added.

---

## Known Limitations / Follow-ups

- **CI, the web benchmark and the by-hand browser rows** of the #1385 matrix are still to run. Placement (the drop's `translate()` with `transform-box: view-box`) was checked in Chromium only.
- **The tear's points are measured, not derived.** They depend on the logo (1024 × 414) and the gears `<svg>` (829 px) keeping their sizes; the browser tests fail if either changes or shrinks.
- **A window shorter than about 700 px cuts off the bottom of the machine** rather than squeezing the logo; the top stays in view.
- **Rest of #1382:** carts, rails, tunnels and shutters (#1390), hopper and crates (#1392), then Godot's jaw spit (#1386), timed around this tear.

---

## Reviewer's Guide

### File-Level Changes

| Change | Details | Files |
|---|---|---|
| Oil tear. | <ul><li>`tear()`, `tear_stop()`, the `TEAR_*` and `SPLASH*` constants; `hung()` keeps the tip still.</li><li>Added to `build_css()` and, last, to `build_parts()`.</li><li>`flex-shrink: 0` on both loading `<svg>`s, in `build_css()`.</li></ul> | `.github/scripts/build_loading_machine.py` |
| More steam. | <ul><li>`STEAM` and four `pump-steam` puffs in `pump()`.</li></ul> | `.github/scripts/build_loading_machine.py` |
| Generated blocks. | <ul><li>New CSS and SVG between the existing markers, identical in both pages.</li></ul> | `custom_shell.html`, `test_shell.html` |
| Guide. | <ul><li>What is on the screen; a longer cycle; the tear's points and sizes.</li></ul> | `files/docs/Loading_Screen_Machine.md` |
| Generator tests. | <ul><li>7 tests: cycle, timeline, easing, landing, hiding, splash, look and layer.</li></ul> | `tests/ci/test_loading_machine.py` |
| Browser tests. | <ul><li>Sizes, eye, face edge, gear 1, splash and hiding, on both pages.</li><li>The same eye check in 650, 600 and 500 px high windows.</li></ul> | `tests/ci/test_web_test_shell.py` |

**Where to start:** the `# ---- oil tear` section of the generator, top to bottom. Run `python .github/scripts/build_loading_machine.py --check`: the HTML diff is only inside the marked blocks. Then the `# ---- oil tear` section at the end of `test_loading_machine.py`, and the last test in `test_web_test_shell.py`.

### Assessment against linked issues

| Issue | Objective | Addressed | Explanation |
|---|---|---|---|
| <https://github.com/ikostan/SkyLockAssault/issues/1385> | Every 12 s an oil drop forms under Godot's right eye, runs down the cheek, falls onto gear 1 and splashes | ✅ | Key Changes 1–2; timeline tests in Python and in the browser. The by-hand browser check is still open. |
| <https://github.com/ikostan/SkyLockAssault/issues/1385> | The drop is black and visible on the face and on the background at real size | ✅ | Black with a grey outline and shine; `test_oil_tear_is_black_and_drawn_last`; rendered frames. |
| <https://github.com/ikostan/SkyLockAssault/issues/1385> | The logo is unchanged, and nothing else in the scene changes when the drop lands | ✅ | The logo `<svg>` is outside the markers; the diff adds only tear parts. Existing machine tests unchanged and passing. |
| <https://github.com/ikostan/SkyLockAssault/issues/1385> | Drift check, player-page check and `--check` pass | ✅ | Locally. |
| <https://github.com/ikostan/SkyLockAssault/issues/1385> | All GUT, gdUnit4, Playwright, and lint jobs pass, with no test cases removed | ⏳ | No test case removed; Playwright and the CI tests pass locally. CI not run yet; no GDScript changes. |
| <https://github.com/ikostan/SkyLockAssault/issues/1385> | The PR's milestone note is added under `files/docs/milestones/` | ✅ | This note. |

---

## Contributors

### Human contribution (@ikostan)

- **Planning**
  - Came up with the tear: Godot "cries" a drop that oils a gear, tying the logo to the machine.
  - Moved the tear's start into the right eye, at 7 o'clock on its ring, after seeing the first version.
  - Asked for the drop to form a little lower, hanging from a tip that stays still while it grows, and for more steam from the pump.
  - Found, with a screenshot from his own browser, that the drop formed between the eyes in a shorter window, which led to the `flex-shrink: 0` fix and its test.
  - Approved the bigger drop and splash (1.4× and about 1.6×) after the first draft, and the #1385 draft as sub-task 3 of #1382 in Milestone 27.5.
- **Decisions**
  - Settled #1385's scope and test matrix: black oil, the 12 s cycle, the logo left unchanged, no oil smear on the gear.
  - Planned the jaw spit (#1386) around the tear.
- **Testing and coordination**
  - Reviewed the prototype GIFs, attaches the issue's GIFs by hand, and controls review, CI and the merge.

### Bots / AI contributions
