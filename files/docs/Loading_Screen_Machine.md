# Loading Screen Machine

The web loading screen (`#loading` in `custom_shell.html` and `test_shell.html`)
shows the Godot logo and, below it, five gears that turn once every 6 s. The
gears drive a small machine, planned in
[#1382](https://github.com/ikostan/SkyLockAssault/issues/1382). Everything is
inline SVG and CSS in the page: no JavaScript and no extra files, because Godot
exports only the shell page itself.

## Contents

- [What is on the screen](#what-is-on-the-screen)
- [One source: the generator](#one-source-the-generator)
- [Running it](#running-it)
- [Rules the generator keeps](#rules-the-generator-keeps)
- [Adding a part](#adding-a-part)
- [Size](#size)

## What is on the screen

- **Five traced gears** (#1381): 6 s per turn, alternating directions. They
  are the clock for everything else.
- **Pump** (#1383): a crank pin on gear 1 drives a rod, a piston, a spring, a
  pressure gauge and steam from the chimney, a cloud of six puffs (#1385); one
  stroke per gear turn.
- **Conveyor and drive belt** (#1384): a conveyor under gear 5, whose bottom
  teeth rest on the belt, so the belt runs at gear 5's tip speed. A crossed
  drive belt from a pulley on gear 5's axle (radius 45) to one on the left
  roller (radius 15) turns the rollers clockwise, 3 times per gear turn, while
  gear 5 turns counter-clockwise.
- **Carts, rails, tunnels and shutters** (#1390): rails on the ground between
  two tunnels, each an arch with a keystone, dark inside. Two carts take turns,
  each on a 4 s loop, 2 s apart: a cart rolls out of the left tunnel, under the
  whole conveyor, brakes to a stop under the conveyor's end, stands there for
  0.8 s (the time a crate has to drop in, #1392) and rolls into the right
  tunnel. So one cart stops under the conveyor's end every 2 s. A roll-up
  shutter in each arch is up before a cart reaches it and comes down after it
  has passed; the cart then goes back from the right tunnel to the left one
  while both shutters are down, so no cart appears or vanishes in view. The
  conveyor is drawn over the carts.
- **Hopper and crates** (#1392): a hopper on a post over the conveyor's start,
  right of gear 5, with a gate under its outlet. Every 2 s the gate swings open
  and a crate falls onto the belt, rides it to the right roller at the belt's
  speed, rolls a quarter turn round the roller with the belt and drops straight
  down into the cart standing under the conveyor's end, 0.3 s after the cart
  stops. The crate sticks out over the rim, and the cart takes it into the
  right tunnel. Each crate's run, hopper to cart, is one gear turn (6 s), so
  three are on their way at once; the belt's speed and gear 5's place fix the
  ride (about 4.1 s), so each run starts with the crate waiting about 0.3 s in
  the hopper, out of sight. A crate never appears or vanishes in view: as it
  lands, a crate drawn in the cart shows in the same place, and 0.05 s later
  the falling one goes back into the hopper behind its front; the cart's crate
  is hidden again only when the cart goes back unseen.
- **Godot's jaw and the spat crates** (#1386): once per gear turn the logo's
  lower jaw drops 20 logo units, at 0.95 s, and shuts by 1.85 s. Three crates
  leave the mouth 0.2 s apart (1.02, 1.22 and 1.42 s), a quarter of their size,
  grow to full size within 0.1 s, fly a low arc below the tear and the logo's
  "Game engine", turning once, and land in the top of the hopper 0.93 s later.
  Three go in per 6 s and one comes out every 2 s, so the hopper's count
  balances. A crate has a grey outline, so it shows on the black face. It ends
  behind the hopper's front and waits there, out of sight, until the next spit.
- **Oil tear** (#1385): every 12 s a black drop of oil grows from the grey ring
  of the Godot logo's right eye, at 7 o'clock, hanging from its tip, which
  doesn't move while it grows; then it runs down the cheek, hangs at the face's
  lower edge, falls onto gear 1 and splashes into five droplets that fade. It is
  drawn last, over the face and the gears; it does not change the logo. It is
  the only part on a 12 s clock (two gear turns), so the whole scene repeats every
  12 s; the carts' 4 s, the crates' and the spit's 6 s and the shutters' and the
  gate's 2 s divide it.

## One source: the generator

`.github/scripts/build_loading_machine.py` writes the machine into both
pages, between four marker pairs:

- `/* LOADING-MACHINE:CSS:START */` … `END`: the machine's CSS, in `<style>`,
  after the gears' own CSS;
- `<!-- LOADING-MACHINE:JAW:START -->` … `END`: the logo's lower jaw, inside the
  logo's `<svg>`: its own path with `class="godot-jaw"` added, the only change
  to the logo;
- `<!-- LOADING-MACHINE:SVG:START -->` … `END`: the gears `<svg>` opening tag
  (`viewBox`, width, `overflow`);
- `<!-- LOADING-MACHINE:PARTS:START -->` … `END`: the machine's SVG, just before
  the gears' `</svg>`.

The traced gears and their CSS (#1381) sit outside the markers and are not
generated. Never edit the marked blocks by hand: change the script and run it.

Each part is drawn by its own module in `.github/scripts/loading_machine/`, on
the shared style, clock and layout in `style.py`:

- `style.py`: colours, the 6 s clock (`PERIOD`), the `viewBox` and size, gears
  1 and 5, the ground line;
- `pump.py`: pump and steam (#1383, #1385);
- `conveyor.py`: conveyor and drive belt (#1384);
- `tear.py`: oil tear (#1385);
- `railway_timing.py`: where the carts and tunnels stand, when the carts roll
  and the shutters move, and the railway's rules (#1390);
- `railway.py`: the carts, rails, tunnels and shutters, drawn, with their
  keyframes (#1390); each cart is drawn with the crate it carries;
- `crates.py`: the hopper, its gate and the crates, their run timed against
  the carts in `railway_timing.py`, drawn, with their keyframes, and the crates'
  rules (#1392);
- `spit.py`: Godot's jaw and the crates he spits, timed against the hopper in
  `crates.py` and the tear in `tear.py`, and their rules (#1386).

The script itself holds the markers, the CSS check, `build_css()` and
`build_parts()`, which put the parts together, and the command line. No file is
over 1000 lines; a new part gets a module of its own.

## Running it

From the repository root:

```bash
# write both pages
python .github/scripts/build_loading_machine.py

# check only (what CI does): exit 1 and name the page if it is out of date
python .github/scripts/build_loading_machine.py --check
```

The script uses only the Python standard library. Running it again on
up-to-date pages changes nothing. `tests/ci/test_loading_machine.py` runs the
check in CI, together with the drift check from #1193, which keeps the two pages
identical outside their `TEST-ONLY` blocks.

The tests are split the same way, one file per part:

- `tests/ci/test_loading_machine.py`: `--check`, markers, the CSS check, sizes;
- `tests/ci/test_loading_machine_pump_conveyor.py`: pump, conveyor and drive
  belt, read from the written page;
- `tests/ci/test_loading_machine_tear.py`: oil tear, read from the written page;
- `tests/ci/test_loading_machine_railway.py`: carts, tunnels and shutters, read
  from the written page;
- `tests/ci/test_loading_machine_crates.py`: hopper, gate and crates, read from
  the written page;
- `tests/ci/test_loading_machine_spit.py`: the jaw and the spat crates, read from
  the written page, and that nothing else in the logo changed;
- `tests/ci/test_loading_screen_machine_browser.py`: pump, conveyor and the
  railway in the real page (Playwright);
- `tests/ci/test_loading_screen_tear_browser.py`: oil tear and short or tall
  windows in the real page;
- `tests/ci/test_loading_screen_crates_browser.py`: hopper and crates in the
  real page;
- `tests/ci/test_loading_screen_spit_browser.py`: the jaw and the spat crates in
  the real page.

Their shared readers are in `tests/ci/loading_machine_helpers.py` (among
them `keyframe_track()` and `track_at()`, which follow one number through a
written `@keyframes` rule as the browser interpolates it) and
`tests/ci/shell_helpers.py`; the fixtures (`generator`, `pump_part`,
`conveyor_part`, `tear_part`, `railway_part`, `railway_timing`, `crates_part`,
`spit_part`, `shell_page`) are in `tests/ci/conftest.py`.
The browser tests stay directly in `tests/ci/`, as CI's browser shard runs
`tests/ci/*.py`.

## Rules the generator keeps

The script checks its CSS before writing anything and stops with an error if a
rule is broken:

- **Every `@keyframes` stop is between 0% and 100%.** A browser silently drops a
  stop outside that range; in a draft this sent a cart backwards.
- **Motion uses `transform` only** (`translate()`, `rotate()` and `scale()`
  inside it), never the separate `rotate` / `translate` / `scale` properties:
  those need Chrome/Edge 104+, and the README supports Chrome and Edge 90+.
  Other properties, such as the steam's `opacity`, may be animated too. A static
  start angle becomes a negative `animation-delay`.
- **The railway keeps #1390's rules** (`check_carts()`, `cart_jump()` in
  `railway_timing.py`): the carts never overlap and stay on the rails between
  the arches' middles, only one cart waits in the left tunnel, and there is a
  time of at least 0.1 s with both shutters down to send a cart back. The
  shutters are timed from the carts' rolls (`shutter_times()`), so moving an
  arch or changing a cart's timeline moves them too.
- **The crates keep #1392's rules** (`check_crates()` in `crates.py`): one
  crate leaves the hopper per cart, their cycle divides 12 s, the run fits in
  it with time left to wait in the hopper, a crate dips below a cart's rim only
  once the cart stands under the conveyor's end and lands at least 0.2 s before
  it leaves, it fits in the cart and below a shut shutter's top, and, checked
  every 5 ms, no crate runs into the gate, touches gear 5 or cuts into the belt
  round the right roller. The gate shuts only once the crate it dropped is out
  of its reach (`gate_clear()`), and before the next crate waits on it.
- **The spit keeps #1386's rules** (`check_timing()` and `check_path()` in
  `spit.py`): a spit has as many crates as the gate drops until the next one,
  the spits divide 12 s, every crate leaves while the jaw is open and lands
  before the next spit, and the jaw never moves while the tear is on it (2.03 to
  3.12 s, measured on the page); checked every 5 ms, a crate passes below the
  logo's text, goes in through the hopper's top, not its side, and ends hidden
  behind its front.

## Adding a part

1. Write a module in `.github/scripts/loading_machine/` with a function that
   returns the part's CSS rules and SVG lines, like `pump()` in `pump.py`.
2. Time it off `PERIOD` (one gear turn, 6 s). A computed motion is written as
   `STEPS` keyframes per turn (see `keyframes()`). A part that runs less often
   needs a cycle that divides 12 s, like the tear's `TEAR_PERIOD`, set with its
   own `animation-duration` rule (`.machine .anim.tear`); the carts (4 s) and
   shutters (2 s) do the same (`.machine .anim.carts`, `.machine .anim.shutters`).
   A part that must jump (a cart going back unseen) uses a stop with
   `animation-timing-function: steps(1, start)`, not two stops a few
   milliseconds apart, so nothing is drawn on the way. To hand a part over to
   another one in the same place (a landed crate to the crate drawn in the
   cart, #1392), let the two overlap for a moment rather than swap on the same
   instant: a frame on that instant could show neither.
3. A belt's moving marks (`stroke-dashoffset`) must move a whole number of
   mark pairs per gear turn, and the belt must be a whole number of pairs
   long, or the marks jump where the path starts and ends. The conveyor's
   rollers are placed for this (`place_left_roller()`,
   `place_right_roller()`).
4. Import it in the script, and add its CSS to `build_css()` and its SVG to
   `build_parts()`.
5. Give it its own test files, then run the script and `pytest
   tests/ci/test_loading_machine*.py tests/ci/test_loading_screen_*.py`.

## Size

The gears are drawn 1.45x their old size: the traced gears' 1280-unit-wide
area, 256 px wide before, is now about 371 px. The gears `<svg>` itself grew
more, from 256 to 829 px wide (about 3.24x), because its `viewBox` grew too, to
`viewBox="-650 0 2860 960"`: room on the left for the pump, and on the right and
below for the conveyor, the hopper, the rails and the tunnels (the right arch
ends at x = 2166, inside the box's right edge at 2210; the hopper's top is at
y = 465, below the box's top). The size is fixed, not tied to the
window, so a part drawn over the logo (the oil tear, #1385) keeps its place:
the tear's points (`TEAR_EYE`, `TEAR_DRIP`, `TEAR_LAND`) are in the gears
`<svg>`'s units, measured for a 1024 x 414 logo above an 829 px gears `<svg>`.
The same goes for `MOUTH` and `LOGO_TEXT` in `spit.py`. If either size changes,
measure them again;
`test_oil_tear_follows_the_face_onto_gear_1` fails first. Neither `<svg>` may
shrink: `#loading` is a flex column, and in a window shorter than about 700 px
it used to squeeze the logo (to 322 px high at 600 px) but not the gears, which
put the drop between the eyes. The generated CSS sets `flex-shrink: 0` on both.
It also centres the content with auto margins instead of the page's
`justify-content: center`: centred when it fits, and in a shorter window its top
stays in view and only the bottom is cut off. With `center`, a short window cut
off both ends, and the page's `overflow: hidden` kept the top out of reach
(`justify-content: safe center` would do the same but needs Chrome/Edge 115+).
`test_oil_tear_stays_on_the_eye_in_a_short_window` checks 650, 600 and 500 px,
and `test_loading_screen_is_centred_when_it_fits` checks 1080, 900 and 720 px.
Everything fits in a 1280 x 720 window; a window shorter than about 700 px cuts
off the bottom.
