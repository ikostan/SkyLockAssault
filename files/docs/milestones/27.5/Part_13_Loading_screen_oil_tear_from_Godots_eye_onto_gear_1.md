<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# Loading screen: oil tear from Godot's eye onto gear 1

## PR Summary

**Title:** Add oil tear animation to loading screen  
**PR:** [#1397](https://github.com/ikostan/SkyLockAssault/pull/1397)  
**Branch:** `loading-screen-oil-tear-from-godots-eye-onto-gear-1` → `main`  
**Author:** @ikostan  
**Resolves:**

- [#1385 – [TASK] Loading screen: oil tear from Godot's eye onto gear 1](https://github.com/ikostan/SkyLockAssault/issues/1385)
- [#1396 – [TASK] Loading screen: more steam from the pump, a cloud of six puffs per stroke](https://github.com/ikostan/SkyLockAssault/issues/1396)

**Milestone:** Milestone 27.5: Separate test-only web code from production builds  
**Labels:** `web`, `GUI`, `TASK`

### Purpose

Sub-tasks 3 and 7 of the #1382 epic. After #1383 and #1384 the Godot logo sat above the loading-screen machine but took no part in it, and the pump's two steam puffs were easy to miss.

This PR adds, through the generator, a drop of oil that Godot "cries" every 12 s: it grows from the grey ring of the logo's right eye at 7 o'clock, runs down the cheek, hangs at the face's lower edge, falls onto gear 1 and splashes. The logo itself is not changed; the tear is drawn over it. The pump now puts out a cloud of six steam puffs on each stroke (#1396). In a window shorter than the loading content, the logo is no longer squeezed and only the bottom is cut off, so the tear always starts on the eye.

| Preset | Page | Before | After |
|---|---|---|---|
| `Web` (players) | `custom_shell.html` | Gears, pump with two steam puffs, conveyor and drive belt; the logo takes no part; a short window squeezes the logo | The oil tear every 12 s and a six-puff steam cloud; a short window keeps the logo's size and cuts off only the bottom |
| `Web_benchmark` | `custom_shell.html` | Same as `Web` | Same as `Web` |
| `Web_test` | `test_shell.html` | Same as `Web` | Same as `Web`: the generated blocks are identical in both pages |
| `Web_thread_off` | `test_shell.html` | Same as `Web_test` | Same as `Web_test` |

---

## Key Changes

### 1. Oil tear (`.github/scripts/build_loading_machine.py`, `tear()`)

- **Where:** three points in the gears `<svg>`'s units: the drop's tip forms at (−24, −610), half way across the right eye's grey ring at 7 o'clock; it drips at (204, −296), the face's lower edge above gear 1; it lands at (204, 150), on top of gear 1. The drip and landing points are #1385's; the start is not (see Design Decisions). The script states how they were measured and why the two `<svg>`s must keep their sizes (`TEAR_EYE`, `TEAR_DRIP`, `TEAR_LAND`).
- **Drop:** black, 56 × 90 units (about 16 × 26 px), the path from #1385, with a 4-unit `#3d3d3d` outline and an `#3d3d3d` shine at (−11, 7), radii 5.5 × 10, so it shows on the black face.
- **Timeline** (12 s cycle, `TEAR_PERIOD`): grows 0–0.8 s, hanging from its tip on the eye's ring; waits; runs down the cheek 1.2–2.6 s, speeding up evenly the whole way along one smooth curve; hangs from the face's edge by its tip and stretches 2.6–2.9 s; falls onto gear 1 2.9–3.35 s, speeding up; flattens and vanishes in 0.06 s. Then nothing until the next tear.
- **Splash:** at 3.35 s five black droplets with 4-unit grey outlines (radius 11, 10, 10, 11, 8) burst out to (−80, −55), (−35, −100), (30, −105), (80, −65) and (105, −15) from the landing spot and fade in 0.55 s.
- `transform: translate() scale()` and `opacity` only, as the generator's rules require. Drawn as the machine's last layer, over the face and the gears.

### 2. The drop hangs from its tip

- `TEAR_EYE` is where the drop's tip sits while it forms; the drop grows downwards from it. The drop is scaled about its origin, 48 units below its tip (`TEAR_TIP`, where its path starts), so each keyframe that must keep the tip still puts the origin `TEAR_TIP` × the y scale below the tip (`hung()` in `tear()`). Between two such stops the origin and the scale both change linearly, so the tip stays still in between too.
- The same holds while the drop hangs at the face's edge and stretches (2.6–2.9 s): its tip stays at the edge.

### 3. The run down the cheek is computed

- 28 keyframes, one every 0.05 s (`RUN_STEPS`, `running()` in `tear()`). The share of the path covered grows with the square of the time, so the drop starts from rest and gets faster on every step, from about 10 to 427 units/s. The path is one quadratic curve through the same midpoint as before, half way down and 18 units to the right; the drop stretches most there (`scale(1, 1.1)`).
- Before (Sourcery on #1397), one ease-in stop ran to the cheek's midpoint and a linear stop ran from there to the edge, so the drop suddenly slowed down half way, and the path had a kink at the midpoint. The ease-in curve is now used only for the fall onto gear 1.

### 4. More steam from the pump (#1396)

- Four more puffs (`STEAM`, class `pump-steam`) beside the first two, started 0.7–1.75 s earlier in the stroke, so each stroke puts out a cloud of six. They use the first two puffs' `pump-puff` keyframes; the first two are unchanged, so `test_pump_steam_appears_late_and_clears_for_next_turn` still checks them as before.
- Asked for by @ikostan while #1385 was in progress; #1396 was opened for it afterwards and ships here.

### 5. Short windows: the logo keeps its size, and only the bottom is cut off

- `#loading` is a flex column. In a window shorter than about 700 px it squeezed the logo `<svg>` (322 px high instead of 414 at 600 px; the drawing shrinks with it) but not the gears `<svg>`, so the drop, placed in the gears' units, formed between the eyes. @ikostan found this in his own browser window; every render and test until then had used 1280 × 720, where nothing is squeezed. The generated CSS now sets `#loading > svg { flex-shrink: 0; }`.
- With `flex-shrink: 0` and the page's `justify-content: center`, a short window then cut off both ends (the logo's top 41 px at 600 px, 91 px at 500 px), out of reach under the page's `overflow: hidden` (CodeRabbit on #1397). The generated CSS now overrides it: `#loading { justify-content: flex-start; }` and auto margins above the first and below the last child. Auto margins share out free space but never go below 0, so the content is centred when it fits and starts at `#loading`'s 5 px padding when it doesn't. In windows that fit (1080, 900 and 720 px) the content sits exactly where it did before.

### 6. A 12 s part in a 6 s machine

- Every other part uses the shared `.machine .anim` duration (6 s). The tear's parts carry an extra `tear` class, and `.machine .anim.tear { animation-duration: 12s; }` overrides it.

### 7. Guide (`files/docs/Loading_Screen_Machine.md`)

- "What is on the screen" lists the tear and the pump's steam cloud; "Adding a part" explains a part with a longer cycle; "Size" names the tear's points, the tests that guard the sizes, why neither `<svg>` may shrink, and why a short window cuts off only the bottom.

### 8. Generator tests (`tests/ci/test_loading_machine.py`, 13 new tests, 17 runs)

They read the written page, not the generator's constants, except where noted.

- `test_pump_puts_out_a_steam_cloud`: six puffs at the chimney, four with different start times within the turn.
- `test_tear_stop_preserves_impact_and_burst_timing` (start, impact, burst, end; reads the generator): each time becomes a valid percentage stop within 0–100%, at that time to within 1 ms. Added by CodeRabbit with exact strings; reworked so a harmless change of decimals doesn't fail it.
- `test_tear_stop_keeps_impact_and_burst_apart` (reads the generator): the landing (3.35 s) and the splash's burst (3.36 s) get two stops, in order; the cycle runs 0% to 100%.
- `test_oil_tear_cycle_divides_12_s`: 12 s, a whole number of gear turns; all 6 tear parts carry `anim tear`.
- `test_oil_tear_follows_its_timeline`: place and stretch at 0, 0.8, 1.2, 2.6, 2.9, 3.35 and 3.41 s.
- `test_oil_tear_tip_stays_still_before_it_drops` (forming under the eye; hanging from the face): the tip's place at every stop of those phases.
- `test_oil_tear_tip_is_the_drop_path_start` (reads the generator): `TEAR_TIP` is where the drop's path starts.
- `test_oil_tear_stops_are_in_order_and_speed_up`: stops in order from 0% to 100%; ease-in only on the fall (2.9 s).
- `test_oil_tear_speeds_up_all_the_way_down_the_cheek`: at least 20 stops from 1.2 s to 2.6 s, none with its own easing; the speed starts near 0 and rises on every step; the run ends at the drip point.
- `test_oil_tear_lands_on_gear_1`: the landing spot is inside gear 1's tip circle, on its top half, straight below the drip point.
- `test_oil_tear_drop_hides_between_tears`: opacity 0 after the landing, size 0 at both ends of the cycle.
- `test_oil_tear_splash_bursts_when_the_drop_lands`: 5 droplets, their radii and outline, burst at 3.35 s, gone 0.55 s later, at most 110 units out, upwards.
- `test_oil_tear_is_black_and_drawn_last` (reads `build_parts()`): the machine's top layer, the drop over its splash, black with the grey outline and shine.

### 9. Browser tests (`tests/ci/test_web_test_shell.py`, 7 new tests, 22 runs on both pages)

Real DOM, stubbed engine.

- `test_oil_tear_follows_the_face_onto_gear_1`, 1280 × 720:
  - the logo is 1024 × 414 and the gears `<svg>` 829 px wide (attributes and boxes), so a size change fails here instead of making the drop miss;
  - at 0.5 s the drop's tip is on the right eye's grey ring (off the pupil and off the face, read with `isPointInFill()`), at 7 o'clock (± 30 minutes), with the drop below it; at 0.1, 0.3, 0.8 and 1.15 s the tip is in the same place (± 0.3 px);
  - at 2.7 s its top is on the face and just below it is not, read from the logo's own paths;
  - at 3.3 s it is falling over gear 1; at 3.35 s it is inside gear 1's tip circle;
  - at 3.5 s the 5 droplets show; at 4, 6, 9 and 11.99 s neither the drop nor a droplet is seen (the existing `PAINTED` check).
- `test_oil_tear_runs_down_the_cheek_speeding_up`: from 1.2 s to 2.6 s, every 0.1 s step goes further than the one before.
- `test_oil_tear_restarts_only_after_two_gear_turns` (added by CodeRabbit): no splash while the drop falls, no tear at 6.5 s, and the same tear, same size and tip, again at 12.5 s.
- `test_pump_steam_cloud_follows_the_stroke`: six puffs; none seen at 1 s, at least four at 3 s, none just before the turn ends, and the same cloud at 9 s as at 3 s (the last check added by CodeRabbit).
- `test_oil_tear_stays_on_the_eye_in_a_short_window`, at 1280 × 650, 600 and 500: the logo keeps 1024 × 414, its top is at `#loading`'s padding (5 px) and only the bottom is cut off, and the drop's tip still forms at 7 o'clock on the right eye's ring.
- `test_loading_screen_is_centred_when_it_fits`, at 1080, 900 and 720: the space above the logo equals the space below the gears.
- `test_loading_screen_recentres_after_resizing_across_fit_boundary` (added by CodeRabbit): one page resized just above, at and just below the height where the content fits, and back: centred, then only the bottom cut off, then centred again.
- The drop's place is read from its own origin and tip (`getScreenCTM()`), not from its box, which changes as it stretches. The eye check is shared (`_assert_tear_starts_on_the_right_eye()`).

---

## Design Decisions

- **The tear starts at 7 o'clock on the right eye's ring, not at #1385's (55, −585).** At #1385's point the drop formed below the ring, at about 5 o'clock. @ikostan asked for it to appear in the eye, at a clock position read like a watch, chose 7 o'clock after trying 8, then asked for the drop to sit a little lower with a still tip: it now hangs from its tip on the ring. The path down the cheek still ends at #1385's drip point.
- **The run is computed, not eased.** A CSS timing function covers one pair of stops, so an ease-in through a midpoint either ends half way or loses the curve. 28 stops with linear timing between them give an even speed-up along a smooth curve, like the pump's 48 computed stops per turn.
- **The fall keeps the prototype's ease-in.** `cubic-bezier(0.55, 0, 1, 0.45)` ends at full speed, so the drop covers its last 25 px in the last 0.01 s before it lands. That is what the approved GIFs show; the browser test takes the landing at 3.35 s for that reason.
- **Auto margins, not `justify-content: safe center`.** Both keep the top in view in a short window, but `safe center` needs Chrome/Edge 115+ and the README supports 90+. The override sits in the generated CSS, after the page's own `#loading` rule, so the pages' hand-written CSS outside the markers is not edited.
- **The steam ships in this PR.** #1396 was opened after the work was done on this branch; the epic's sub-task list says so.
- **Black drop, not the grey of the first draft.** As in #1385: it is oil. The grey outline and shine keep it visible on the black face; over the grey background it shows solid black.
- **One `@keyframes` rule per droplet.** The prototype used CSS variables in the separate `translate` property; five plain `transform` rules are easier to read and test.
- **No oil smear on the gear.** Dropped in #1385 (its fade-out looked like the animation resetting).
- **Out of scope:** any change to the gears after the drop lands; changing the logo; a window-sized machine; carts and tunnels (#1390); hopper and crates (#1392); the jaw spit (#1386), which is timed around this tear.

**Behavior changes to expect:**

- All four presets: every 12 s an oil drop runs from Godot's right eye onto gear 1 and splashes while the WASM loads, and the pump puts out a six-puff steam cloud on every stroke.
- In a window shorter than about 700 px the loading screen keeps its size and its top in view, and the bottom of the machine is cut off; before, the logo was squeezed.
- The GPU warning modal, the loading progress and the hand-off to the game are unchanged. No JavaScript added.

---

## Verification

| State | Result |
|---|---|
| Local, `tests/ci/test_loading_machine.py` (Python 3.13) | 79/79 (62 existing, 17 new runs) |
| Local, `tests/ci/test_web_test_shell.py` (Playwright, Chromium) | 63/63 (41 existing, 22 new runs) |
| Local, drift check and player-page check (`tests/ci/test_player_shell.py`) | Pass |
| Local, all of `tests/ci` | The same 387 failures and errors as on `main` (missing `gdtoolkit`, and a read-only file test that fails as root); none in the loading-screen, shell or player-page tests |
| Local, `build_loading_machine.py --check` | Exit 0: both pages up to date |
| Local, Black on the script and the two test files | Clean |
| Rendered frames (Chromium, animations paused, 1280 × 720 and 1280 × 600) | Drop growing from its still tip on the right eye's ring at 7 o'clock, speeding up down the cheek, hanging at the face's edge, falling onto gear 1; splash at 3.4 s; six-puff steam cloud; full-size logo at 600 px |
| CI, `d249f9e` | Pass: Browser Functional Tests (build and all three shards), Markdown Lint, CI/CD Infrastructure Tests |
| CI, `c1d92b2` (head) | Running when this note was written |
| CI, skipped by design | GUT, gdUnit4, GDScript lint and docstring contract (no GDScript changes); YAML Lint (no YAML changes); Performance Benchmark (runs only when GDScript or the benchmark's own files change) |

**Breaking the code on purpose** (local copy, undone after the run):

| Change | Fails |
|---|---|
| Landing spot moved to (204, 60), above gear 1 | `test_oil_tear_follows_its_timeline`, `test_oil_tear_lands_on_gear_1`, `test_oil_tear_splash_bursts_when_the_drop_lands`, and the browser test on both pages |
| Start moved to (120, −585), off the eye | `test_oil_tear_follows_its_timeline`, and the browser test on both pages |
| Start put back at #1385's (55, −585), below the ring | The browser test on both pages ("on the grey ring") |
| Start at 8 o'clock on the ring, not 7 | The browser test on both pages ("at 8.0 o'clock") |
| Drop's origin left half way to the tip-held place at 0.8 s (the tip drifts while it grows) | `test_oil_tear_follows_its_timeline`, `test_oil_tear_tip_stays_still_before_it_drops[forming-under-the-eye]`, the tear's browser tests on both pages |
| The run as before Sourcery's finding (one ease-in stop to the midpoint, linear after it) | `test_oil_tear_speeds_up_all_the_way_down_the_cheek`, `test_oil_tear_runs_down_the_cheek_speeding_up` on both pages |
| Drip point moved up to (204, −360), mid-face | `test_oil_tear_follows_its_timeline`, and the browser test on both pages |
| Splash droplets never fade (`opacity: 1` at the end) | `test_oil_tear_splash_bursts_when_the_drop_lands`, and the browser test on both pages |
| Tear on a 6 s cycle | `test_tear_stop_preserves_impact_and_burst_timing[end]`, `test_oil_tear_restarts_only_after_two_gear_turns` on both pages |
| Tear stops rounded to whole percents | `test_tear_stop_preserves_impact_and_burst_timing[impact]`, `test_tear_stop_keeps_impact_and_burst_apart`, `test_oil_tear_stops_are_in_order_and_speed_up` |
| Tear stops written with 4 decimals instead of 3 (harmless) | Nothing |
| Two of the four extra steam puffs removed | `test_pump_puts_out_a_steam_cloud`, `test_pump_steam_cloud_follows_the_stroke` on both pages |
| `flex-shrink: 0` removed | `test_oil_tear_stays_on_the_eye_in_a_short_window` at 650, 600 and 500 px on both pages |
| Back to `justify-content: center` (no `flex-start`, no auto margins) | `test_oil_tear_stays_on_the_eye_in_a_short_window` at all three heights on both pages |
| `flex-start` without the auto margins | `test_loading_screen_is_centred_when_it_fits` at all three heights on both pages |
| No bottom auto margin | `test_loading_screen_is_centred_when_it_fits` at all three heights, `test_loading_screen_recentres_after_resizing_across_fit_boundary` and `test_loading_machine_renders` on both pages |
| Gears `<svg>` 800 px wide | `test_gears_svg_has_the_fixed_size`, `test_check_reports_all_stale_pages_without_writing`, `test_loading_machine_renders` and the tear's browser test on both pages |

**Still to run by hand** (#1385 and #1396 test matrices): the `Web` export in Chrome, Firefox and Safari, and in an older Chrome or Edge (90–103) if one is at hand:

- the drop grows in place under the right eye, its tip still, and doesn't slide in from the side (see Known Limitations), stays on the face, speeds up down the cheek, drips from its edge and lands on gear 1; the splash shows;
- a steam cloud rises from the chimney on every stroke and clears before the next;
- in a window shorter than about 700 px the logo keeps its size and only the bottom is cut off;
- nothing else changes; no console errors.

Then the itch.io page after the deploy from `main`.

---

## Review

- **CodeRabbit** (Minor, functional correctness): in a window shorter than the loading content, `justify-content: center` with `flex-shrink: 0` cut off the top as well as the bottom, out of reach under `overflow: hidden`, contradicting the guide. Fixed with auto margins in `4cbb097` (Key Changes 5); thread resolved.
- **CodeRabbit** (pre-merge description check): the PR description was the empty template. Filled in, with `Closes #1385` and `Closes #1396`.
- **CodeRabbit** (generated tests, `b7d4257`): four tests (above). Kept; `test_tear_stop_preserves_impact_and_burst_timing` reworked in `f0ba28d` to check timing instead of exact strings, with `test_tear_stop_keeps_impact_and_burst_apart` added, and issue numbers added to the docstrings.
- **Sourcery** (Medium, "Tear abruptly changes speed"): the ease-in ended at the cheek's midpoint, so the drop slowed down half way. Fixed in `c1d92b2` (Key Changes 3), with a generator test and a browser test that both fail on the old run.
- **Sourcery** (linked issues, at `b7d4257`): #1385 5 of 8 met, #1396 4 of 7 met; the rest are CI, benchmark and by-hand checks.
- **DeepSource**: static analysis only; no inline findings.
- **Dismissed:** Ruff S314 (`xml.etree` on untrusted data) and ast-grep's ReDoS warning on a regex built from a name, both in `tests/ci/test_loading_machine.py`: the XML is the generator's own output, and the names are literals in the tests. LanguageTool's style notes on this file.

---

## Known Limitations / Follow-ups

- **Firefox and Safari not checked yet.** The machine uses `transform-box: view-box`, and the drop grows and stretches with `scale()` about its origin. If a browser placed the view-box reference at the `viewBox`'s corner (−650, 0) instead of at (0, 0), the drop would slide in from the side while it grows, stretches and flattens; its position at full size would still be right. All placement here was checked in Chromium only (Firefox and WebKit could not be installed in the test environment). If it shows, the fix is to scale the drop in a group of its own with `transform-box: fill-box` and `transform-origin` at its tip.
- **No benchmark run on this PR.** The Performance Benchmark job runs only when GDScript or the benchmark's own files change, so changes to the shell pages never trigger it. The loading screen stops once `#loading` is hidden, so the in-game numbers can't change; the loading screen's own cost while the WASM loads isn't measured. Adding the `web_shell` filter to the benchmark's trigger would cover it (a separate task).
- **The tear's points are measured, not derived.** They depend on the logo (1024 × 414) and the gears `<svg>` (829 px) keeping their sizes; the browser tests fail if either changes or shrinks.
- **A window shorter than about 700 px cuts off the bottom of the machine.**
- **Rest of #1382:** carts, rails, tunnels and shutters (#1390), hopper and crates (#1392), then Godot's jaw spit (#1386), timed around this tear.

---

## Reviewer's Guide

### File-Level Changes

| Change | Details | Files |
|---|---|---|
| Oil tear. | <ul><li>`tear()`, `tear_stop()`, the `TEAR_*`, `RUN_STEPS` and `SPLASH*` constants; `hung()` keeps the tip still, `running()` computes the run.</li><li>Added to `build_css()` and, last, to `build_parts()`.</li></ul> | `.github/scripts/build_loading_machine.py` |
| More steam (#1396). | <ul><li>`STEAM` and four `pump-steam` puffs in `pump()`.</li></ul> | `.github/scripts/build_loading_machine.py` |
| Short windows. | <ul><li>`flex-shrink: 0` on both loading `<svg>`s; `justify-content: flex-start` and auto margins on `#loading`, in `build_css()`.</li></ul> | `.github/scripts/build_loading_machine.py` |
| Generated blocks. | <ul><li>New CSS and SVG between the existing markers, identical in both pages.</li></ul> | `custom_shell.html`, `test_shell.html` |
| Guide. | <ul><li>What is on the screen; a longer cycle; the tear's points, sizes and short windows.</li></ul> | `files/docs/Loading_Screen_Machine.md` |
| Generator tests. | <ul><li>13 tests: steam, stops, cycle, timeline, still tip, run speed, landing, hiding, splash, look and layer.</li></ul> | `tests/ci/test_loading_machine.py` |
| Browser tests. | <ul><li>Eye, face edge, gear 1, splash, hiding and restart, run speed and steam, on both pages.</li><li>Short and tall windows, and resizing across the fit height.</li></ul> | `tests/ci/test_web_test_shell.py` |

**Where to start:** the `# ---- oil tear` section of the generator, top to bottom, then `STEAM` in `pump()` and the `#loading` rules in `build_css()`. Run `python .github/scripts/build_loading_machine.py --check`: the HTML diff is only inside the marked blocks. Then the `# ---- oil tear` section at the end of `test_loading_machine.py`, and the tear, steam and window tests at the end of `test_web_test_shell.py`.

### Assessment against linked issues

| Issue | Objective | Addressed | Explanation |
|---|---|---|---|
| <https://github.com/ikostan/SkyLockAssault/issues/1385> | Every 12 s an oil drop forms under Godot's right eye, runs down the cheek, falls onto gear 1 and splashes | ✅ | Key Changes 1–3; timeline, tip and speed tests in Python and in the browser. Forms on the eye's ring at 7 o'clock, as @ikostan chose. The by-hand browser check is still open. |
| <https://github.com/ikostan/SkyLockAssault/issues/1385> | The drop is black and visible on the face and on the background at real size | ✅ | Black with a grey outline and shine; `test_oil_tear_is_black_and_drawn_last`; rendered frames. |
| <https://github.com/ikostan/SkyLockAssault/issues/1385> | The logo is unchanged, and nothing else in the scene changes when the drop lands | ✅ | The logo `<svg>` is outside the markers; the drop lands without changing the gears. The loading screen's layout changes only in windows shorter than the content (Key Changes 5). |
| <https://github.com/ikostan/SkyLockAssault/issues/1385> | Drift check, player-page check and `--check` pass | ✅ | Locally and in CI. |
| <https://github.com/ikostan/SkyLockAssault/issues/1385> | All GUT, gdUnit4, Playwright, and lint jobs pass, with no test cases removed | ✅ | No test case removed. Browser tests and Markdown lint pass in CI on `d249f9e`; GUT, gdUnit4 and GDScript lint are skipped (no GDScript changes). `c1d92b2` was still running. |
| <https://github.com/ikostan/SkyLockAssault/issues/1385> | The PR's milestone note is added under `files/docs/milestones/` | ✅ | This note. |
| <https://github.com/ikostan/SkyLockAssault/issues/1396> | The chimney puts out a cloud of six puffs on every pump stroke, and it clears before the next stroke | ✅ | Key Changes 4; `test_pump_puts_out_a_steam_cloud`, `test_pump_steam_cloud_follows_the_stroke`. |
| <https://github.com/ikostan/SkyLockAssault/issues/1396> | The first two puffs and the rest of the pump are unchanged | ✅ | `test_pump_steam_appears_late_and_clears_for_next_turn` and the pump tests unchanged and passing. |
| <https://github.com/ikostan/SkyLockAssault/issues/1396> | Drift check, player-page check and `--check` pass; all jobs pass with no test cases removed; milestone note added | ✅ | As for #1385. |

---

## Contributors

### Human contribution (@ikostan)

- **Planning**
  - Came up with the tear (Godot "cries" a drop that oils a gear, tying the logo to the machine) and with the bigger steam cloud.
  - Moved the tear's start into the right eye, at 7 o'clock on its ring, after seeing the first version, and asked for the drop to sit lower with a tip that stays still while it grows.
  - Approved the bigger drop and splash (1.4× and about 1.6×) after the first draft, the #1385 draft as sub-task 3 of #1382, and #1396 as sub-task 7.
- **Decisions**
  - Settled #1385's and #1396's scope and test matrices: black oil, the 12 s cycle, the logo left unchanged, no oil smear on the gear, the steam shipped in this PR.
  - Planned the jaw spit (#1386) around the tear.
- **Review triage and testing**
  - Found, with a screenshot from his own browser, that the drop formed between the eyes in a shorter window, which led to the `flex-shrink: 0` fix and its tests.
  - Triaged CodeRabbit's cut-off-top finding, its description check and its generated tests, and Sourcery's speed finding, and chose which fixes to push and when.
- **Coordination**
  - Opened #1397, kept the milestone note out of the PR until the fixes were done, attached the GIFs by hand, and controls review, CI and the merge.

### Bots / AI contributions

- **@claude (Opus 5.5)**: the tests and the docs, and the fixes for the review findings.
- **@coderabbitai**: found the cut-off top in short windows, flagged the empty PR description, and added four tests.
- **@sourcery-ai**: found the drop slowing down half way down the cheek, and checked the PR against #1385 and #1396.
- **@deepsource-io**: static analysis, no findings.
