# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# .github/scripts/build_loading_machine.py

"""
Write the loading-screen machine into both web pages (#1382).

The loading screen (``#loading`` in ``custom_shell.html`` and ``test_shell.html``)
shows the Godot logo and, below it, five traced gears that turn once every 6 s
(#1381). This script owns everything the gears drive, and writes it into both
pages between four marker pairs, so the two pages can't drift apart:

* ``/* LOADING-MACHINE:CSS:START */`` … ``END``: the machine's CSS, in ``<style>``,
  right after the gears' own CSS;
* ``<!-- LOADING-MACHINE:JAW:START -->`` … ``END``: the logo's lower jaw, inside
  the logo's ``<svg>`` (its own path, with a class added);
* ``<!-- LOADING-MACHINE:SVG:START -->`` … ``END``: the gears ``<svg>`` opening
  tag (its ``viewBox``, size and ``overflow``);
* ``<!-- LOADING-MACHINE:PARTS:START -->`` … ``END``: the machine's SVG, just
  before the gears' ``</svg>``.

Each part is drawn by its own module in ``.github/scripts/loading_machine/``
(``pump.py``, ``conveyor.py``, ...), on the shared style, clock and layout in
``style.py``; this script puts them together and writes them.

Nothing outside the markers is touched; running the script again gives the same
pages. ``--check`` writes nothing and exits 1 if a page differs from what the
script would write (a hand edit, or a change here that wasn't run).

Rules the output keeps, checked before anything is written:

* Every ``@keyframes`` stop is between 0% and 100%. A browser silently drops a
  stop outside that range.
* Motion is animated with the ``transform`` property only (``translate()``,
  ``rotate()`` and ``scale()`` inside it), never with the separate ``rotate`` /
  ``translate`` / ``scale`` properties: those need Chrome/Edge 104+, and the
  README supports Chrome and Edge 90+. Other properties, such as the steam's
  ``opacity``, may be animated too.

Parts so far:

* #1383: a pump worked by a crank pin on gear 1 (more steam puffs added in
  #1385);
* #1384: a conveyor under gear 5, driven by gear 5 through a crossed drive
  belt. Both belts loop on a whole number of mark pairs, so their marks show no
  seam where the path starts and ends;
* #1385: an oil tear from Godot's right eye onto gear 1, once every 12 s (two
  gear turns), the only part on a 12 s clock;
* #1390: two carts on rails between two tunnels, taking turns on a 4 s cycle
  each, so one stops under the conveyor's end every 2 s; a roll-up shutter in
  each tunnel's arch, timed from the carts' motion, hides a cart that waits
  inside or goes back from the right tunnel to the left one;
* #1392: a hopper over the conveyor's start, whose gate drops a crate onto the
  belt every 2 s; the crate rides to the right roller, rolls over it and drops
  into the waiting cart, which takes it into the right tunnel. Each crate's
  run is one gear turn, so three are on their way at once;
* #1386: once per gear turn Godot's lower jaw drops and he spits three crates
  into the top of the hopper, as many as its gate drops until the next spit.

Usage::

    python .github/scripts/build_loading_machine.py          # write both pages
    python .github/scripts/build_loading_machine.py --check  # CI: verify only
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

# The parts live in the loading_machine package next to this script. Python
# puts the script's own folder on the import path when it runs it, from any
# folder; the tests, which load it from its file, add that folder first.
from loading_machine.conveyor import conveyor
from loading_machine.crates import cart_crate, crates
from loading_machine.pump import pump
from loading_machine.railway import railway
from loading_machine.spit import jaw_svg, spit
from loading_machine.style import PERIOD, VIEW, WIDTH
from loading_machine.tear import tear

REPO_ROOT = Path(__file__).resolve().parents[2]
PAGES = (REPO_ROOT / "custom_shell.html", REPO_ROOT / "test_shell.html")

MARKERS = {
    "css": ("/* LOADING-MACHINE:CSS:START */", "/* LOADING-MACHINE:CSS:END */"),
    "jaw": ("<!-- LOADING-MACHINE:JAW:START -->", "<!-- LOADING-MACHINE:JAW:END -->"),
    "svg": ("<!-- LOADING-MACHINE:SVG:START -->", "<!-- LOADING-MACHINE:SVG:END -->"),
    "parts": (
        "<!-- LOADING-MACHINE:PARTS:START -->",
        "<!-- LOADING-MACHINE:PARTS:END -->",
    ),
}
"""Marker pairs, by the block the script writes between them."""

INDENT = {"css": " " * 10, "jaw": " " * 10, "svg": " " * 10, "parts": " " * 12}
"""Indentation of each block, matching the lines around it."""

# ---------------------------------------------------------------- blocks


def build_css() -> list[str]:
    """
    The machine's CSS: shared animation settings, then each part's rules.

    Returns:
        list[str]: CSS lines, without indentation.
    """
    pump_css, _ = pump()
    conveyor_css, _ = conveyor()
    railway_css, *_ = railway()
    crates_css, *_ = crates()
    spit_css, _ = spit()
    tear_css, _ = tear()
    css = [
        (
            "/* Loading-screen machine (#1382), written by"
            " .github/scripts/build_loading_machine.py */"
        ),
        ".machine * { transform-box: view-box; }",
        (
            f".machine .anim {{ animation-duration: {PERIOD:g}s;"
            " animation-timing-function: linear; animation-iteration-count:"
            " infinite; }"
        ),
        # #loading is a flex column: in a window shorter than the logo and the gears
        # (about 700 px) it would squeeze the logo, and the tear would miss the eye.
        "#loading > svg { flex-shrink: 0; }",
        # Centred when it fits; when it doesn't, its top stays in the window and only
        # the bottom is cut off. Auto margins share out free space but never go below
        # 0, while justify-content: center overflows at both ends, and the page's
        # overflow: hidden keeps the cut-off top out of reach (CodeRabbit, #1397).
        # justify-content: safe center needs Chrome/Edge 115+; the README supports 90+.
        # These come after the page's own #loading rule, so they win over it.
        "#loading { justify-content: flex-start; }",
        "#loading > :first-child { margin-top: auto; }",
        "#loading > :last-child { margin-bottom: auto; }",
        *pump_css,
        *conveyor_css,
        *railway_css,
        *crates_css,
        *spit_css,
        *tear_css,
    ]
    validate_css(css)
    return css


def build_svg_tag() -> list[str]:
    """
    The gears ``<svg>`` opening tag: bigger box, fixed width, overflow visible.

    Returns:
        list[str]: One line.
    """
    view = " ".join(f"{v:g}" for v in VIEW)
    return [
        f'<svg viewBox="{view}" width="{WIDTH}" style="overflow: visible" '
        'xmlns="http://www.w3.org/2000/svg" preserveAspectRatio="xMidYMid meet">'
    ]


def build_parts() -> list[str]:
    """
    The machine's SVG, drawn after (over) the traced gears.

    Returns:
        list[str]: SVG lines, without the block's indentation.
    """
    _, pump_svg = pump()
    _, conveyor_svg = conveyor()
    _, under, carts, over = railway(cart_crate())
    _, stand, crate_svg, hopper = crates()
    _, spit_svg = spit()
    _, tear_svg = tear()
    parts = (
        *pump_svg,
        *under,
        *stand,
        *crate_svg,
        *carts,
        *over,
        *spit_svg,
        *hopper,
        *conveyor_svg,
        *tear_svg,
    )
    return [
        '<g class="machine">',
        # The carts roll on the rails, in and out of the tunnels behind their
        # shutters and arches, and under the conveyor, which is drawn over them.
        # The crates ride in front of the hopper's stand, out of the hopper's
        # bin and down behind a cart's body into it, so a crate in a cart shows
        # over the rim. The spat crates fly over the face and the gears and end
        # behind the hopper's front. The tear goes last, so it is drawn over the
        # face and the gears.
        *(f"  {line}" for line in parts),
        "</g>",
    ]


BLOCKS: dict[str, Callable[[], list[str]]] = {
    "css": build_css,
    "jaw": jaw_svg,
    "svg": build_svg_tag,
    "parts": build_parts,
}

KEYFRAMES = re.compile(
    r"@keyframes\s+([\w-]+)\s*\{((?:[^{}]*\{[^{}]*\})*)\s*\}",
    re.DOTALL | re.IGNORECASE,
)
"""One ``@keyframes`` rule, over any number of lines: its name and its body."""

SEPARATE = re.compile(r"(?<![\w-])(rotate|translate|scale)\s*:", re.IGNORECASE)
"""A separate ``rotate`` / ``translate`` / ``scale`` property, in any letter case."""

STOP = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)%")
"""
One keyframe selector given as a percentage, including ``.5%`` and ``-.5%``.

ASCII digits only, and at least one digit after a decimal point: CSS reads
``55.%`` as a number and a stray ``.``, so a browser drops that stop.
"""


def validate_css(lines: Sequence[str]) -> None:
    """
    Stop if the CSS breaks one of the rules in the module docstring.

    Only keyframe selectors are checked, so a percentage inside a declaration
    such as ``translate(-50%, 0)`` is not taken for a stop. CSS ignores letter
    case in at-rules, property names and ``from`` / ``to``, and so does this check.

    Args:
        lines: Generated CSS lines.

    Raises:
        ValueError: A keyframe stop outside 0-100% or not a percentage, a
            ``@keyframes`` rule that can't be read, or a separate rotate /
            translate / scale property.
    """
    css = "\n".join(lines)
    rules = KEYFRAMES.findall(css)
    if len(rules) != css.lower().count("@keyframes"):
        raise ValueError(
            "a @keyframes rule could not be read; its stops were not checked"
        )
    for name, body in rules:
        for selectors in re.findall(r"([^{}]*)\{[^{}]*\}", body):
            for stop in (s.strip() for s in selectors.split(",")):
                if stop.lower() in ("from", "to"):
                    continue
                if not STOP.fullmatch(stop):
                    raise ValueError(
                        f"keyframe stop {stop!r} in {name} is not a percentage"
                    )
                if not 0 <= float(stop[:-1]) <= 100:
                    raise ValueError(f"keyframe stop {stop} outside 0-100% in {name}")
    separate = SEPARATE.findall(css)
    if separate:
        raise ValueError(
            "separate transform properties need Chrome/Edge 104+:"
            f" {sorted(set(separate))}"
        )


def render(page: str) -> str:
    """
    Rewrite the four marked blocks of a page.

    Args:
        page: The page's text.

    Returns:
        str: The page with fresh blocks; unchanged outside the markers.

    Raises:
        ValueError: A marker pair is missing, appears more than once, is out of
            order or not laid out as expected, or overlaps another pair.
    """
    spans: list[tuple[int, int, str]] = []
    for start, end in MARKERS.values():
        # Count each marker on its own: the lazy pattern would match START, START, END
        # once and delete the second START, and it never sees an extra END.
        starts, ends = page.count(start), page.count(end)
        if starts != 1 or ends != 1 or page.index(start) > page.index(end):
            raise ValueError(
                f"expected one {start} … {end} pair in that order, "
                f"found {starts} START and {ends} END"
            )
        spans.append((page.index(start), page.index(end) + len(end), start))
    # Check every pair before replacing anything: a block that contains another
    # pair would be rewritten over it, deleting that pair and what it holds.
    spans.sort()
    for (_, outer_end, outer), (inner_start, _, inner) in zip(spans, spans[1:]):
        if inner_start < outer_end:
            raise ValueError(f"{inner} sits inside the {outer} block")
    for key, (start, end) in MARKERS.items():
        pattern = re.compile(
            rf"(?P<head>[ \t]*{re.escape(start)}\n)(?P<body>.*?)(?P<tail>["
            rf" \t]*{re.escape(end)})",
            re.DOTALL,
        )
        body = "".join(f"{INDENT[key]}{line}\n" for line in BLOCKS[key]())
        page, count = pattern.subn(
            lambda m, body=body: m["head"] + body + m["tail"], page
        )
        # A single, ordered pair can still miss the pattern (text after START on
        # its line): nothing is replaced, and --check would call a stale block current.
        if count != 1:
            raise ValueError(f"{start} must be the last thing on its line")
    return page


def main(argv: Sequence[str] | None = None) -> int:
    """
    Write or check the pages.

    Args:
        argv: Command-line arguments; ``sys.argv[1:]`` when None.

    Returns:
        int: 0 when written or up to date, 1 when ``--check`` finds a stale page,
        2 when a page has broken markers or the CSS breaks a rule (nothing is
        written then).
    """
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument(
        "pages",
        nargs="*",
        type=Path,
        default=list(PAGES),
        help="pages to write (default: both)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="write nothing; exit 1 if a page is out of date",
    )
    args = parser.parse_args(argv)

    # Render every page before writing any, so a broken page later in the list
    # can't leave an earlier one rewritten and the two shells out of step.
    stale: dict[Path, str] = {}
    for path in args.pages:
        text = path.read_text(encoding="utf-8")
        try:
            fresh = render(text)
        except ValueError as error:
            print(f"{path}: {error}", file=sys.stderr)
            return 2
        if fresh != text:
            stale[path] = fresh
    if args.check:
        for path in stale:
            print(
                f"{path} is out of date: run python"
                " .github/scripts/build_loading_machine.py",
                file=sys.stderr,
            )
        return 1 if stale else 0
    for path, fresh in stale.items():
        path.write_text(fresh, encoding="utf-8", newline="\n")
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
