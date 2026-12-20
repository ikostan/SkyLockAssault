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
  gear 5 turns counter-clockwise. The belt runs empty for now: the hopper and
  crates come in #1392.
- **Carts, rails, tunnels and shutters** (#1390): rails on the ground between
  two tunnels, each an arch with a keystone, dark inside. Two carts take turns,
  each on a 4 s loop, 2 s apart: a cart rolls out of the left tunnel, under the
  whole conveyor, brakes to a stop under the conveyor's end, stands there for
  0.8 s (the time a crate will need to tip in, #1392) and rolls into the right
  tunnel. So one cart stops under the conveyor's end every 2 s. A roll-up
  shutter in each arch is up before a cart reaches it and comes down after it
  has passed; the cart then goes back from the right tunnel to the left one
  while both shutters are down, so no cart appears or vanishes in view. The
  carts run empty for now; the conveyor is drawn over them.
- **Oil tear** (#1385): every 12 s a black drop of oil grows from the grey ring
  of the Godot logo's right eye, at 7 o'clock, hanging from its tip, which
  doesn't move while it grows; then it runs down the cheek, hangs at the face's
  lower edge, falls onto gear 1 and splashes into five droplets that fade. It is
  drawn last, over the face and the gears; the logo itself is not changed. It is
  the only part on a 12 s clock (two gear turns), so the whole scene repeats every
  12 s; the carts' 4 s and the shutters' 2 s divide it.

## One source: the generator

`.github/scripts/build_loading_machine.py` writes the machine into both
pages, between three marker pairs:

- `/* LOADING-MACHINE:CSS:START */` … `END`: the machine's CSS, in `<style>`,
  after the gears' own CSS;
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
  keyframes (#1390).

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
- `tests/ci/test_loading_screen_machine_browser.py`: pump, conveyor and the
  railway in the real page (Playwright);
- `tests/ci/test_loading_screen_tear_browser.py`: oil tear and short or tall
  windows in the real page.

Their shared readers are in `tests/ci/loading_machine_helpers.py` and
`tests/ci/shell_helpers.py`; the fixtures (`generator`, `pump_part`,
`conveyor_part`, `tear_part`, `railway_part`, `railway_timing`, `shell_page`)
are in `tests/ci/conftest.py`.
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
   milliseconds apart, so nothing is drawn on the way.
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
below for the conveyor, the rails and the tunnels (the right arch ends at
x = 2166, inside the box's right edge at 2210). The size is fixed, not tied to the
window, so a part drawn over the logo (the oil tear, #1385) keeps its place:
the tear's points (`TEAR_EYE`, `TEAR_DRIP`, `TEAR_LAND`) are in the gears
`<svg>`'s units, measured for a 1024 x 414 logo above an 829 px gears `<svg>`.
If either size changes, measure them again;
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
