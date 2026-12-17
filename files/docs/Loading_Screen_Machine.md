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
  pressure gauge and a steam puff; one stroke per gear turn.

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

## Adding a part

1. Write a function in the script that returns the part's CSS rules and SVG
   lines, like `pump()`.
2. Time it off `PERIOD` (one gear turn, 6 s). A computed motion is written as
   `STEPS` keyframes per turn (see `keyframes()`).
3. Add its CSS to `build_css()` and its SVG to `build_parts()`.
4. Run the script, then `pytest tests/ci/test_loading_machine.py
   tests/ci/test_web_test_shell.py`.

## Size

The gears are drawn 1.45x their old size: the traced gears' 1280-unit-wide
area, 256 px wide before, is now about 371 px. The gears `<svg>` itself grew
more, from 256 to 829 px wide (about 3.24x), because its `viewBox` grew too, to
`viewBox="-650 0 2860 960"`: room on the left for the pump, and on the right and
below for the parts that #1382 adds next. The size is fixed, not tied to the
window, so a part drawn over the logo (the oil tear, #1385) keeps its place.
Everything fits in a 1280 x 720 window; a window shorter than about 720 px cuts
off the bottom.
