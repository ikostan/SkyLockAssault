<!-- markdownlint-disable MD001 MD036 MD013 MD033 table-column-style -->
# Loading screen: hopper drops crates onto the conveyor and into the carts

## PR Summary

**Title:** Loading screen hopper drops crates onto the conveyor and into the carts  
**PR:** [#1450](https://github.com/ikostan/SkyLockAssault/pull/1450)  
**Branch:** `loading-screen-hopper-drops-crates-onto-the-conveyor-and-into-the-carts` → `main`  
**Author:** @ikostan  
**Resolves:**

- [#1392 – [TASK] Loading screen: hopper drops crates onto the conveyor and into the carts](https://github.com/ikostan/SkyLockAssault/issues/1392)

**Also carries** (merged into this branch before the PR was opened, not part of #1392; Key Changes 11):

- [#1434 – ci(docs): pause the docstring bot's schedule](https://github.com/ikostan/SkyLockAssault/pull/1434)
- [#1441 – Automation/weekly gdscript docs](https://github.com/ikostan/SkyLockAssault/pull/1441)
- `f8a41b3` (the docstring bot's design, `Docstring_Bot.md`, for #1432) and `88e42f4` (Release Drafter counts pre-releases)

**Milestone:** Milestone 27.5: Separate test-only web code from production builds  
**Labels:** `web`, `testing`, `python`

### Purpose

A sub-task of the #1382 epic, split from #1384. After #1384 and #1390 a conveyor ran under gear 5 and a cart stopped under its end every 2 s, but both ran empty.

This PR adds, through the generator, a hopper on a post over the start of the belt, right of gear 5. Every 2 s the gate under it swings open and a crate falls onto the belt, rides it to the right roller, rolls over the roller with the belt and drops into the cart standing under the conveyor's end; the cart takes it into the right tunnel. Each crate's run, hopper to cart, is one gear turn (6 s), so three crates are on their way at once, one per cart. No crate appears or vanishes in view.

The branch also carries the docstring bot's pause and design, a round of GDScript docstring fixes and two Release Drafter changes (Key Changes 11).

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

Before anything is written: one crate leaves the hopper per cart; the crates' cycle divides 12 s and equals the gears' turn (`PERIOD`, whose 6 s the crates' animation inherits; added in `2e5bd83`); the run fits in it with at least 0.1 s left to wait in the hopper; a crate dips below a cart's rim only once the cart stands under the conveyor's end, and lands at least 0.2 s before the cart leaves; it fits in the cart and below a shut shutter's top; a crate that never dips below the rim is refused (`rim_time()` returns `None` for it, `2e5bd83`); and, every 5 ms over a run, no crate runs into the gate, touches gear 5 or cuts into the belt round the right roller (polygon overlap and distance checks, `overlap()` and `distance_to_polygon()`). The gate shuts only once the crate it dropped is out of its reach (`gate_clear()`, 1.21 s into the run) and before the next crate waits on it. On import, `CRATES` or `CRATE_CYCLE` at 0 or below is refused before `CRATE_TURN` divides by it (`2e5bd83`).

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
- `test_a_crate_leaves_the_hopper_every_2_s_through_the_open_gate`: each crate comes out twice in 12 s, the three 2 s apart; the gate is fully open whenever a crate passes it; it shuts. Its nested `if` is one condition since `fddb738` (Key Changes 10).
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
- `test_no_crate_is_seen_outside_the_hopper_belt_a_cart_or_a_tunnel`: every 0.02 s over 6 s, each crate is in the hopper, falling under the gate, on the belt, rolling round the right roller or dropping into a standing cart; each of those is seen. Its places are read by `_before_roller()` (hopper, falling, belt) and `_at_roller_or_cart()` (roller, cart) since `051fb6b`, which `_where()` checks in that order.

### 10. Review fixes (`fddb738`, `2e02d62`, `051fb6b`, `2e5bd83`)

- **`fddb738`** (@copilot, for @deepsource-io's two findings): the collapsible `if` in `test_a_crate_leaves_the_hopper_every_2_s_through_the_open_gate` merged into one condition; `_where()`'s five `if` checks turned into a table of places.
- **`2e02d62`** (DeepSource Autofix): Black put that condition back on one line.
- **`051fb6b`** (@ikostan): `_where()` split into `_before_roller()` and `_at_roller_or_cart()`, to bring its complexity down. The same checks, in the same order.
- **`2e5bd83`** (@copilot, for @sourcery-ai's six findings):
  - `crates.py`: the cycle must equal `PERIOD`; `rim_time()` returns `None` when a crate never dips below the rim, and `check_crates()` refuses it; `CRATES` and `CRATE_CYCLE` must be above 0 (Key Changes 4).
  - `release_drafter.yml` and `release_drafter_pr.yml`: both jobs in one `release-drafter` concurrency group with `cancel-in-progress: false` (see Review: this can drop a pending main-branch run).
  - `settings.gd`: `InputDefaults` described as a preloaded script, not a resource; `resource_preloader.gd`: `force_reload` described as an editor-only, one-shot reload trigger.

- **`a372528`** (@copilot, for CodeRabbit's Release Drafter finding): each Release Drafter workflow in a group of its own (`release-drafter-main`, `release-drafter-pr`); `Docstring_Bot.md`'s `AMBIGUOUS` row names `--check` as the failing command.
- **After `3536868`** (@claude, for the same Release Drafter finding): both workflows back in one `release-drafter` group, with `queue: "max"`, so PR and main-branch runs never write the draft at once and a waiting main-branch job is never replaced (it feeds `deploy-itch`). The same setting as `benchmark_baselines.yml` (#1111); CI's actionlint step already ignores the `queue` key, which actionlint 1.7.7 doesn't know yet.
- **`5a90772`, `a2a2169`** (@copilot, for Sourcery's 6 s finding): the hopper moved left to x = 1272, the pages regenerated and the note's timings updated. **Reverted** in the commit that adds this line: the hidden wait was down to 0.103 s against the generator's 0.1 s minimum, for no change on screen; #1392 was reworded instead (Review).

### 11. Also in this PR, not part of #1392

| Commit | What | Files |
|---|---|---|
| `89a49fe` (#1434) | The docstring bot's Sunday and Wednesday schedule commented out until epic #1432 lands; manual runs still work | `.github/workflows/bi_weekly_gd_docstrings.yml` |
| `f8a41b3` | The docstring bot's design for #1432: truth checks, the ledger, the Wednesday check run, PR checkbox sign-off, the rolling "needs a human" issue; linked from the automation plan, the Wednesday check added to its bot calendar | `files/docs/Docstring_Bot.md` (new), `files/docs/Dev_Automation_Plan.md` |
| `88e42f4` | Release Drafter counts published pre-releases (`include-pre-releases: true`), so a pre-release's tag (v0.9.131, handed out twice) isn't resolved again | `.github/release-drafter.yml` |
| `bf5f308` (#1441) | GDScript docstrings added or fixed in five files: `SFX_ASSET_MAP` values are file names, `UI_SFX` keys are input action names, no "cannot be unbound" claim on `CRITICAL_ACTIONS`, `[code]InputEvent[/code]` inside the approved BBCode | `scripts/core/input_layout_migration.gd`, `scripts/core/settings.gd`, `scripts/entities/player.gd`, `scripts/managers/resource_preloader.gd`, `scripts/resources/audio_constants.gd` |
| `2e5bd83` (part), `a372528`, and the commit after `3536868` | Release Drafter concurrency: one shared group, then one group each, then one shared group with `queue: max`; the two GDScript docstrings above (Key Changes 10) | `.github/workflows/release_drafter.yml`, `release_drafter_pr.yml`, `settings.gd`, `resource_preloader.gd` |

---

## Design Decisions

- **Part of each 6 s run is spent waiting in the hopper (about 0.3 s).** #1392 asked for the drop, ride and tip to take exactly 6 s. With the belt at gear 5's tip speed (96.55 units/s) and the hopper clear of gear 5, the ride alone is about 4.1 s, and the rest would need a fall of 300–1000 units or a hopper over gear 5. The cycle stays 6 s, one crate every 2 s, three on their way; the waiting is out of sight, as the issue's diagram's first state ("In the hopper"). #1392's requirement was reworded to match: each crate's run, from the hopper to a cart, is one gear turn (6 s), including a short hidden wait in the hopper.
- **The crate rolls over the roller instead of flying off.** The belt is slow, so a crate would not leave it at the top: it turns with the belt a quarter turn, its face on the belt, and drops straight down from the belt's side. That never cuts into the belt and lands it with its left face over the cart's centre line, inside the cart.
- **Hand-over with an overlap.** Landing and stepping back on the same instant could show neither crate on that frame; a first draft did, in a paused-frame check at the landing. The falling crate now stays 0.05 s over the cart's crate.
- **A crate that looks the same turned 90°**, so the quarter-turned crate and the upright one in the cart are the same picture.
- **The gate shuts only once the crate is out of its reach**, computed, not hand-timed; moving the hopper or the drop moves it too.
- **The carts are unchanged.** The crates are timed against `railway_timing.py`; `railway.py` only gained the `cargo` it draws in each cart.
- **Out of scope:** filling the hopper from the top (#1386); the carts' timing (#1390); the oil tear (#1385).

**Behavior changes to expect:**

- All four presets: while the WASM loads, crates drop from the hopper onto the belt every 2 s, ride it and drop into the carts, which take them into the right tunnel.
- The GPU warning modal, the loading progress and the hand-off to the game are unchanged. No JavaScript added.
- The docstring bot no longer runs on a schedule (#1434). Release Drafter counts published pre-releases, and its two workflows wait for each other (Key Changes 11).

---

## Verification

| State | Result |
|---|---|
| Local, generator tests (Python 3.13) on `2e5bd83`: `test_loading_machine.py`, `test_loading_machine_pump_conveyor.py`, `test_loading_machine_tear.py`, `test_loading_machine_railway.py`, `test_loading_machine_crates.py` | All pass (28 new runs) |
| Local, browser tests (Playwright, Chromium) on `2e5bd83`: `test_web_test_shell.py`, `test_loading_screen_machine_browser.py`, `test_loading_screen_tear_browser.py`, `test_loading_screen_crates_browser.py` | All pass (8 new runs) |
| Local, the above with the drift check and player-page check (`tests/ci/test_player_shell.py`) on `2e5bd83` | 233/233 |
| Local, `tests/ci` collected against `main` | No test case removed; 36 added |
| Local, `build_loading_machine.py --check` on `2e5bd83` | Exit 0: both pages up to date |
| Local, Black, flake8 (88 characters, code and docstrings) and pylint on `crates.py` and both crate test files at `2e5bd83`; yamllint on both Release Drafter workflows | Clean (pylint 10.00/10) |
| Local, the checks `2e5bd83` added, tried by hand | A 4 s cycle with 2 crates (divides 12 s) is refused ("must match the animation period"); a crate kept above the rim is refused, by the fit check, before the new "must dip below a cart's rim" check is reached |
| File sizes | Largest file in the PR 793 lines (`scripts/core/settings.gd`); `crates.py` 712 |
| Rendered frames (Chromium, animations paused, 1280 × 720, 4× zoom) | Gate opens, crate falls out and lands on the belt, rides, rolls over the roller and drops behind the cart's front into it; the cart carries it into the right tunnel; at the landing (2.299–2.351 s) exactly one crate shows in the cart |
| CI, Pull Request Pipeline on `1457647`, `fddb738`, `2e02d62`, `051fb6b` | Cancelled, each by the next push |
| CI, Pull Request Pipeline on `2e5bd83` (run 50685813820) | All 15 jobs pass: Detect Changed Files, GDScript Docstring Contract, GDScript Lint and Format Check, Markdown Lint, YAML Lint, GDUnit4 Unit Tests, GUT Unit Tests, CI/CD Infrastructure Tests (2 jobs), Browser Functional Tests (Build Web Artifact and the Core Web Flows, CI & Security and Threaded Boot Check shards), Performance Benchmark (Desktop and Web) |
| CI, Pull Request Pipeline on `61b474b` (run 50690513461) | All 15 jobs pass, the same jobs |
| CI, Pull Request Pipeline on `a372528` and later (at 23:44 UTC) | `a372528` (Release Drafter workflows and `Docstring_Bot.md` only): running; `5b5964c`: cancelled by the next push; `5a90772`: waiting for approval (pushed by @copilot); `a2a2169`: queued. The revert of the hopper move brings the code back to `5b5964c`'s |
| Local, the Release Drafter workflows after `3536868` | yamllint (`.yamllint.yaml`) and actionlint 1.7.7 with CI's flags (`-ignore` for the `queue` key): pass |
| Local, on the revert of `5a90772` and `a2a2169` | `crates.py` and both pages identical to `5b5964c`; `--check` passes; loading-screen, shell and player-page tests: all pass |
| CI, other checks on `2e5bd83` | DeepSource (Python, JavaScript, Code Formatters): pass, grade A; Release Drafter PR Updates: pass; Sourcery review: skipped (line limit); CodeRabbit: neutral (rate limit) |
| CodeRabbit on `61b474b` and `a372528` | Reviewed `61b474b` (4 findings, description check failed; see Review); its check on `a372528`: neutral (review rate limited) |
| Performance Benchmark on `61b474b` (report only; baseline `7bb3b09`, `main` before this PR) | Desktop and Web: 0 regressions, 0 warnings. Desktop: frame interval p95 17.04 → 16.94 ms, 0 dropped frames. Web: p95 37.30 → 30.90 ms, dropped frames (> 33.4 ms) 868 → 14, object nodes 481.5 → 492.2 (+2%). As on #1430, the run measures the game after `#loading` is hidden, so the loading machine isn't in it, and the PR's GDScript changes are docstrings only: the changes are most likely runner noise |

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

11 review threads: 10 resolved; 1 open (CodeRabbit's Release Drafter thread, answered after the fix below).

- **@deepsource-io** (on `1457647`): 2 inline findings, both in the crate tests: a collapsible nested `if` (major) in `test_a_crate_leaves_the_hopper_every_2_s_through_the_open_gate`, and `_where()`'s cyclomatic complexity of 16 (minor). Fixed by @copilot in `fddb738`, formatted by DeepSource Autofix in `2e02d62`, and `_where()` split by @ikostan in `051fb6b` (Key Changes 10). Its review of `7bb3b09...2e5bd83` finds nothing more; grade A.
- **@sourcery-ai**:
  - Skipped the first push: the account had used its 10,000 free review lines for the month.
  - Then reviewed `2e02d62`: 6 findings, 3 medium and 3 low, all fixed by @copilot in `2e5bd83` (Key Changes 10):
    - Medium, `.github/release-drafter.yml`: two main-branch runs at once can both create a draft for the same tag. Fixed with a shared concurrency group; see the note below.
    - Medium, `crates.py`: a cycle other than `PERIOD` would play at the wrong speed, because the crates inherit the gears' duration. Fixed: refused.
    - Medium, `crates.py`: a crate that never dips below the rim would be accepted and hover. Fixed: `rim_time()` returns `None` and it is refused. With today's layout the fit check already refused such a crate, so the new check is a guard for later layouts.
    - Low, `crates.py`: `CRATES` or `CRATE_CYCLE` at 0 divides by zero. Fixed with a check on import.
    - Low, `resource_preloader.gd` and `settings.gd`: `force_reload` described as a toggle, `InputDefaults` as a resource. Docs fixed.
  - Skipped `2e5bd83` (line limit again), so the fixes have no Sourcery re-review.
  - Checked the linked issue at `5b5964c`: #1392's 15 requirements, 11 met, 1 partly met, 3 to check by hand:
    - Partly met (also an inline finding, medium, `crates.py:204`): "each crate's drop, ride and tip into a cart takes exactly 6 s". The visible movement takes about 5.7 s; the crate waits the rest in the hopper (Design Decisions). @copilot moved the hopper to x = 1272 (`5a90772`), which cut the hidden wait to 0.103 s, 3 ms above the generator's 0.1 s minimum, with nothing changed on screen; reverted (Key Changes 10). Instead #1392's requirement was reworded to match (each crate's run, from the hopper to a cart, is one gear turn, 6 s, including a short hidden wait in the hopper); the thread was answered and resolved.
    - To check by hand: all GUT, gdUnit4, Playwright and lint jobs pass (now done: Verification); no unexplained Web benchmark regression (now done: 0 regressions, 0 warnings); the Web export in Chrome, Firefox and Safari, then itch.io (still open).
- **@copilot**: fixed all review comments on request (`fddb738`, `2e5bd83`) and replied on each Sourcery thread. Its reply on the Release Drafter thread says runs "queue instead of creating duplicate drafts"; that holds for one waiting run only (below).
- **@coderabbitai**:
  - Skipped the first pushes: the free OSS review limit was reached.
  - Then reviewed `7bb3b09...61b474b` (all 23 files): 2 inline findings, 2 more in the review's body, and a failed pre-merge check:
    - Major, `.github/workflows/release_drafter.yml`: with one shared concurrency group, a PR event can replace a pending main-branch Release Drafter job, so that push's `deploy-itch` is skipped (as found in the review below). @copilot split the groups in `a372528`: `release-drafter-main` and `release-drafter-pr`. That stopped PR events from cancelling main-branch jobs, but, as Copilot noted, let a PR run and a main-branch run overlap, reopening Sourcery's duplicate-draft case. Fixed for both in the commit after `3536868`: one shared `release-drafter` group again, with `queue: max`, so every waiting job is kept (up to 100) and run in turn. Answered on the thread.
    - Minor, `files/docs/Docstring_Bot.md`: the `AMBIGUOUS` row said `--audit` fails, but `--audit` only reports and exits 0; `--check` fails. Fixed in `a372528`; thread resolved.
    - Minor (review body), `.github/workflows/bi_weekly_gd_docstrings.yml`: with the schedule paused (#1434), `files/docs/Dev_Automation_Plan.md` still says the bot runs on Sundays and Wednesdays and lists an active Sunday run. Not fixed yet.
    - Minor (review body), `files/docs/Loading_Screen_Machine.md`: the guide says `keyframe_track()` and `track_at()` follow a rule as the browser interpolates it, but they handle only linear motion and `steps(1, start)`, not `steps(1, end)` (`cart-load` at 3.75% would read 0.5, while the browser shows 0). No test reads `cart-load` with them (it has its own reader, `_loaded()`), so this is the guide's wording. Not fixed yet.
    - ast-grep warning (review context): `animation_duration()` builds its regex from a variable. Not a risk: the class names come from the tests' own literals.
    - Pre-merge "Description check": failed; the PR description's template sections (Purpose, Key Changes, Testing, Reviewer's Guide, Contributors, Checklist) aren't filled in.
  - `@coderabbitai review` on `a372528`: already reviewed; `@coderabbitai full review`: the included review limit was reached (one per hour), so `a372528` has no CodeRabbit review.
- **@qodo-code-review**: reviews are paused for this account.
- **@claude (Opus 5.5)**, reviewing the PR at `2e5bd83`:
  - **Release Drafter concurrency could drop a deploy (fixed after `3536868`: one shared group with `queue: max`).** A concurrency group holds one running and one pending job; when another job enters, the pending one is cancelled, even with `cancel-in-progress: false`. With both workflows in one group (`2e5bd83`), a pull request event (a push to any PR) could cancel a pending main-branch Release Drafter job. That job feeds `deploy-itch` in the Main CI/CD Pipeline (`needs: release_drafter`), so that push's deploy would be skipped. `a372528` gives each workflow its own group, which stops that, but a PR run and a main-branch run can again write the draft at the same time (Sourcery's duplicate-draft case). One shared group with `queue: max` (allowed with `cancel-in-progress: false`; up to 100 waiting jobs, run in order) would do both.
  - **The `2e5bd83` checks have no tests.** The crate tests still run 28 cases; no case covers a cycle other than `PERIOD`, a crate that never dips below the rim, or a zero `CRATES`. The import check also can't catch a value patched after import (a patched `CRATE_CYCLE = 0` still divides by zero in `check_crates()`).
  - **Scope.** Release Drafter and the docstring bot are outside #1392 and a loading-screen PR; Key Changes 11 lists them for reviewers.
  - Checked and fine: `fddb738`, `2e02d62` and `051fb6b` keep the same checks in the same order; the GDScript docstring fixes match the code (`InputDefaults` preloads a script; `force_reload` resets itself and only acts in the editor).

---

## Known Limitations / Follow-ups

- **No tests for the three checks `2e5bd83` added** (Review).
- **Firefox and Safari not checked yet.** The gate turns about its hinge and the crates turn about their centres inside translated groups; checked in Chromium only.
- **No Sourcery review since `2e02d62` and no CodeRabbit review of `a372528`** (free review limits reached).
- **CodeRabbit's open items:** the Release Drafter thread (still open after `a372528`), the docstring bot's schedule in `Dev_Automation_Plan.md`, the readers' wording in the guide, and the PR description (Review).
- **Rest of #1382:** Godot's jaw spits crates into this hopper from the top (#1386).

---

## Reviewer's Guide

### File-Level Changes

| Change | Details | Files |
|---|---|---|
| Hopper and crates. | <ul><li>Layout and clock settings; `spin()`, `on_roller()`, `drop_off()`, `run_times()`, `crate_at()`, `crate_page()`, `gate_clear()`, `gate_angle()`; shapes and checks (`crate_corners()`, `gate_corners()`, `overlap()`, `distance_to_polygon()`, `rim_time()`, `check_crates()`); keyframes and SVG (`crate_keyframes()`, `gate_keyframes()`, `cart_load_keyframes()`, `crate_shape()`, `cart_crate()`, `hopper()`, `crates()`).</li><li>Review fixes: the cycle must equal `PERIOD`, `rim_time()` returns `None`, positive `CRATES` and `CRATE_CYCLE` (`2e5bd83`).</li></ul> | `.github/scripts/loading_machine/crates.py` |
| A crate in each cart. | <ul><li>`cart()` and `railway()` take `cargo`, drawn in the cart before its body.</li></ul> | `.github/scripts/loading_machine/railway.py` |
| Generator. | <ul><li>Crates' CSS in `build_css()`; stand, crates and hopper in `build_parts()`, in the layer order above.</li></ul> | `.github/scripts/build_loading_machine.py` |
| Generated blocks. | <ul><li>New CSS and SVG between the existing markers, identical in both pages.</li></ul> | `custom_shell.html`, `test_shell.html` |
| Guide. | <ul><li>Hopper and crates on the screen, their rules, the hand-over, the hopper's top.</li></ul> | `files/docs/Loading_Screen_Machine.md` |
| Generator tests. | <ul><li>16 tests (28 runs); `crates_part` fixture.</li><li>One condition merged (`fddb738`, `2e02d62`).</li></ul> | `tests/ci/test_loading_machine_crates.py`, `tests/ci/conftest.py` |
| Browser tests. | <ul><li>4 tests on both pages.</li><li>`_where()` split into `_before_roller()` and `_at_roller_or_cart()` (`fddb738`, `051fb6b`).</li></ul> | `tests/ci/test_loading_screen_crates_browser.py` |
| Shared readers. | <ul><li>Keyframe readers moved from the railway tests; the layer test expects the new layers.</li></ul> | `tests/ci/loading_machine_helpers.py`, `tests/ci/test_loading_machine_railway.py` |
| Docstring bot (not #1392). | <ul><li>Schedule paused (#1434); design doc for #1432, linked from the automation plan.</li></ul> | `.github/workflows/bi_weekly_gd_docstrings.yml`, `files/docs/Docstring_Bot.md`, `files/docs/Dev_Automation_Plan.md` |
| GDScript docstrings (not #1392). | <ul><li>#1441's fixes, and two more from Sourcery's review (`2e5bd83`). Docstrings only, no code.</li></ul> | `scripts/core/input_layout_migration.gd`, `scripts/core/settings.gd`, `scripts/entities/player.gd`, `scripts/managers/resource_preloader.gd`, `scripts/resources/audio_constants.gd` |
| Release Drafter (not #1392). | <ul><li>Counts published pre-releases (`88e42f4`).</li><li>One shared concurrency group with `queue: max`, after two other tries (`2e5bd83`, `a372528`; see Review).</li></ul> | `.github/release-drafter.yml`, `.github/workflows/release_drafter.yml`, `.github/workflows/release_drafter_pr.yml` |

**Where to start:** `loading_machine/crates.py` top to bottom: the layout and clock settings, then the run (`run_times()` and `crate_at()`), then the gate and the checks, then the CSS and SVG. Then `build_parts()` for the layers, and the two test files. Then the two Release Drafter workflows, which can affect deploys; the docstring and design-doc commits are documentation only.

### Assessment against linked issues

| Issue | Objective | Addressed | Explanation |
|---|---|---|---|
| <https://github.com/ikostan/SkyLockAssault/issues/1392> | Every 2 s the gate opens and a crate drops onto the belt, rides it and tips into a waiting cart | ✅ | Key Changes 1–3; generator and browser tests. The by-hand browser check is still open. |
| <https://github.com/ikostan/SkyLockAssault/issues/1392> | Crates come out of the hopper and end in a cart that takes them into the right tunnel; no crate appears or vanishes in view | ✅ | Key Changes 3; `test_no_crate_is_seen_outside_the_hopper_belt_a_cart_or_a_tunnel`, `test_a_loaded_cart_moves_right_into_the_right_tunnel`, the hand-over test. |
| <https://github.com/ikostan/SkyLockAssault/issues/1392> | Each crate's run, from the hopper to a cart, is one gear turn (6 s), including a short hidden wait in the hopper | ✅ | Reworded on 2026-12-20 from "takes exactly 6 s"; about 0.3 s of the 6 s is spent waiting in the hopper, out of sight (Design Decisions). |
| <https://github.com/ikostan/SkyLockAssault/issues/1392> | The whole scene loops every 12 s with no jump | ✅ | 6 s, 4 s and 2 s cycles; `test_crates_run_one_gear_turn_2_s_apart`. |
| <https://github.com/ikostan/SkyLockAssault/issues/1392> | Drift check, player-page check and `--check` pass | ✅ | Locally, and in CI (Browser Functional Tests) on `2e5bd83` and `61b474b`. |
| <https://github.com/ikostan/SkyLockAssault/issues/1392> | All GUT, gdUnit4, Playwright, and lint jobs pass, with no test cases removed | ✅ | All 15 jobs pass on `2e5bd83` and `61b474b`; `a372528` (workflows and a doc only) still running. No test case removed. |
| <https://github.com/ikostan/SkyLockAssault/issues/1392> | No unexplained Web benchmark regression | ✅ | 0 regressions, 0 warnings on Desktop and Web (Verification). |
| <https://github.com/ikostan/SkyLockAssault/issues/1392> | The `Web` export checked by hand in Chrome, Firefox and Safari, then the itch.io page | ⏳ | Not done yet; itch.io only after the merge and deploy. |
| <https://github.com/ikostan/SkyLockAssault/issues/1392> | No file in the change is over 1000 lines | ✅ | The largest is 793 lines (`settings.gd`). |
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
  - Paused the docstring bot's schedule (#1434) and planned its redesign (#1432), with the docs check, ledger and sign-off design in `Docstring_Bot.md`; had Release Drafter count pre-releases after v0.9.131 was handed out twice.
- **Review triage and testing**
  - Had @copilot fix every DeepSource and Sourcery finding, and handed it the Release Drafter thread with a chosen model (`claude-sonnet-5.5`).
  - Split `_where()` into two helpers himself (`051fb6b`) to bring its complexity down after Copilot's first fix.
  - Asked Sourcery to resolve its threads once the fixes were in; all 8 of its and DeepSource's threads are resolved.
  - Asked @coderabbitai for a review and a full review once its limit allowed, and handed its Release Drafter finding to @copilot (`a372528`).
  - Had @copilot try to meet the exact 6 s by moving the hopper (`5a90772`), then chose to revert it and reword #1392 instead, keeping the short hidden wait.
  - Asked for this review of the PR and the note's update.
- **Coordination**
  - Started this task after #1390 and #1385 were merged; merged #1434 and #1441 into this branch and opened #1450.
  - Controls the pushes, review, CI and the merge.

### Bots / AI contributions

- **@claude (Opus 5.5)**: the hopper and crates in the generator, the tests, the guide and this note; the docstring bot's pause and design doc, the Release Drafter pre-release fix and the docstring fixes in #1441; the review of the PR at `2e5bd83`.
- **@copilot**: fixed the DeepSource and Sourcery findings (`fddb738`, `2e5bd83`) and replied on each thread.
- **@deepsource-io**: static analysis; 2 inline findings in the crate tests, fixed in `fddb738` and `051fb6b`; its Autofix formatted the fix (`2e02d62`); grade A.
- **@sourcery-ai**: reviewed `2e02d62`: 6 findings (crate checks, Release Drafter, two GDScript docstrings), all fixed in `2e5bd83`; checked #1392's requirements at `5b5964c` (11 of 15 met, the 6 s run partly met, 3 to check by hand); skipped `1457647` and `2e5bd83` (line limit).
- **@coderabbitai**: reviewed `61b474b`: a pending main-branch Release Drafter job could be cancelled (major; fixed with one queued group after `3536868`), a wrong command in `Docstring_Bot.md` (fixed in `a372528`), the paused schedule still in `Dev_Automation_Plan.md`, the readers' wording in the guide, and an unfilled PR description; no review of the first pushes or of `a372528` (rate limits).
- **@qodo-code-review**: reviews paused for this account.
