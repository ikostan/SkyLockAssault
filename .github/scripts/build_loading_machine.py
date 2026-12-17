# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# .github/scripts/build_loading_machine.py

"""
Write the loading-screen machine into both web pages (#1382).

The loading screen (``#loading`` in ``custom_shell.html`` and ``test_shell.html``)
shows the Godot logo and, below it, five traced gears that turn once every 6 s
(#1381). This script owns everything the gears drive, and writes it into both
pages between three marker pairs, so the two pages can't drift apart:

* ``/* LOADING-MACHINE:CSS:START */`` … ``END``: the machine's CSS, in ``<style>``,
  right after the gears' own CSS;
* ``<!-- LOADING-MACHINE:SVG:START -->`` … ``END``: the gears ``<svg>`` opening
  tag (its ``viewBox``, size and ``overflow``);
* ``<!-- LOADING-MACHINE:PARTS:START -->`` … ``END``: the machine's SVG, just
  before the gears' ``</svg>``.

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

Parts so far (#1383): a pump worked by a crank pin on gear 1.

Usage::

    python .github/scripts/build_loading_machine.py          # write both pages
    python .github/scripts/build_loading_machine.py --check  # CI: verify only
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PAGES = (REPO_ROOT / "custom_shell.html", REPO_ROOT / "test_shell.html")

MARKERS = {
    "css": ("/* LOADING-MACHINE:CSS:START */", "/* LOADING-MACHINE:CSS:END */"),
    "svg": ("<!-- LOADING-MACHINE:SVG:START -->", "<!-- LOADING-MACHINE:SVG:END -->"),
    "parts": (
        "<!-- LOADING-MACHINE:PARTS:START -->",
        "<!-- LOADING-MACHINE:PARTS:END -->",
    ),
}
"""Marker pairs, by the block the script writes between them."""

INDENT = {"css": " " * 10, "svg": " " * 10, "parts": " " * 12}
"""Indentation of each block, matching the lines around it."""

# ---------------------------------------------------------------- style and clock

BLACK, BG, PUFF = "#000", "#3d3d3d", "#5a5a5a"
"""Flat style of the gears: black shapes, details in the background grey."""

PERIOD = 6.0
"""Seconds per gear turn (#1381). Everything the gears drive runs on this clock."""

STEPS = 48
"""Keyframes per turn for parts whose motion is computed (crank-slider)."""

# ---------------------------------------------------------------- layout

VIEW = (-650.0, 0.0, 2860.0, 960.0)
"""
The gears ``<svg>``'s ``viewBox``. The traced gears stay at their own
coordinates (0-1280 x 0-853); the box grows left for the pump and right and
down for the parts that come next in #1382, so adding them later doesn't move
anything that is already drawn.
"""

SCALE = 1.45
"""Size of the gears compared with before #1383, so the parts show at real size."""

WIDTH = round(256 * VIEW[2] / 1280 * SCALE)
"""The gears ``<svg>``'s width in CSS pixels (829). Fixed, not tied to the window."""

G1 = (280.4, 265.0, 149.3)
"""Gear 1's centre and tip radius in ``viewBox`` units. It turns counter-clockwise on screen."""

# ---------------------------------------------------------------- pump

CRANK_R = 95.0
"""Crank pin radius on gear 1: between its grey ring (51-72) and its teeth."""

ROD_L = 420.0
"""Connecting rod length."""

AXIS_Y = G1[1]
"""The piston slides along gear 1's centre line."""

CYL_X0, CYL_X1 = -610.0, -40.0
"""Cylinder, open on the right."""

WALL, BORE, HEAD_W = 22.0, 80.0, 60.0
"""Cylinder wall thickness, inner height, and piston head width."""

GAUGE = (-330.0, AXIS_Y - 150.0)
"""Pressure gauge centre, on a stem above the cylinder."""


def crank(t: float) -> tuple[float, float, float]:
    """
    Crank pin position and piston pin x at time ``t``.

    Gear 1 turns counter-clockwise on screen; with y pointing down that is a
    falling angle.

    Args:
        t: Seconds into the gear's turn.

    Returns:
        tuple[float, float, float]: Pin x, pin y, piston pin x.
    """
    angle = math.radians(200) - 2 * math.pi * t / PERIOD
    pin_x = G1[0] + CRANK_R * math.cos(angle)
    pin_y = G1[1] + CRANK_R * math.sin(angle)
    piston_x = pin_x - math.sqrt(ROD_L**2 - (pin_y - AXIS_Y) ** 2)
    return pin_x, pin_y, piston_x


def keyframes(name: str, value_at: Callable[[float], str]) -> str:
    """
    One ``@keyframes`` rule with STEPS + 1 evenly spaced stops over a gear turn.

    Args:
        name: Animation name.
        value_at: Declarations for a time in seconds.

    Returns:
        str: The rule, on one line.
    """
    stops = " ".join(
        f"{100 * k / STEPS:.3f}% {{ {value_at(PERIOD * k / STEPS)} }}"
        for k in range(STEPS + 1)
    )
    return f"@keyframes {name} {{ {stops} }}"


def pump() -> tuple[list[str], list[str]]:
    """
    The pump: crank pin on gear 1, rod, piston, spring, gauge and steam.

    One stroke per gear turn. The piston, spring and gauge follow the crank-slider
    motion, computed here and written as keyframes.

    Returns:
        tuple[list[str], list[str]]: CSS rules and SVG lines.
    """
    samples = [crank(PERIOD * k / 360)[2] for k in range(360)]
    piston_min, piston_max = min(samples), max(samples)
    spring_x0 = CYL_X0 + WALL
    spring_rest = piston_max - HEAD_W - spring_x0
    gx, gy = GAUGE

    def rod(t: float) -> str:
        pin_x, pin_y, piston_x = crank(t)
        angle = math.degrees(math.atan2(pin_y - AXIS_Y, pin_x - piston_x))
        return f"transform: translate({piston_x:.2f}px, {AXIS_Y:g}px) rotate({angle:.3f}deg);"

    def needle(t: float) -> str:
        pressure = (piston_max - crank(t)[2]) / (piston_max - piston_min)
        return f"transform: rotate({-60 + 120 * pressure:.2f}deg);"

    css = [
        keyframes(
            "pump-pin",
            lambda t: "transform: translate({:.2f}px, {:.2f}px);".format(*crank(t)[:2]),
        ),
        keyframes("pump-rod", rod),
        keyframes(
            "pump-head",
            lambda t: f"transform: translate({crank(t)[2]:.2f}px, {AXIS_Y:g}px);",
        ),
        keyframes(
            "pump-spring",
            lambda t: f"transform: scale({(crank(t)[2] - HEAD_W - spring_x0) / spring_rest:.4f}, 1);",
        ),
        keyframes("pump-needle", needle),
        "@keyframes pump-puff { 0%, 55% { opacity: 0; transform: translate(0, 0) scale(0.4); } "
        "62% { opacity: 0.9; } 100% { opacity: 0; transform: translate(10px, -120px) scale(1.6); } }",
        ".pump-pin { animation-name: pump-pin; }",
        ".pump-rod { animation-name: pump-rod; }",
        ".pump-head { animation-name: pump-head; }",
        f".pump-spring {{ animation-name: pump-spring; transform-origin: {spring_x0:g}px {AXIS_Y:g}px; }}",
        f".pump-needle {{ animation-name: pump-needle; transform-origin: {gx:g}px {gy:g}px; }}",
        ".pump-puff { animation-name: pump-puff; transform-box: fill-box; transform-origin: center; }",
        ".pump-puff.late { animation-delay: -0.35s; }",
    ]

    zigzag = " ".join(
        f"L{spring_x0 + spring_rest / 7 * (k + 0.5):.1f} {AXIS_Y + (BORE / 2 - 10) * (-1) ** k:.1f}"
        for k in range(7)
    )
    top = AXIS_Y - BORE / 2 - WALL
    svg = [
        '<g class="pump">',
        f'  <path fill="{BLACK}" d="M{CYL_X0:g} {top:g} H{CYL_X1:g} V{AXIS_Y - BORE / 2:g} '
        f'H{CYL_X0 + WALL:g} V{AXIS_Y + BORE / 2:g} H{CYL_X1:g} V{AXIS_Y + BORE / 2 + WALL:g} H{CYL_X0:g} Z"/>',
        f'  <rect x="{CYL_X0 - 30:g}" y="{AXIS_Y + BORE / 2 + WALL:g}" width="{CYL_X1 - CYL_X0 + 40:g}" '
        f'height="18" rx="9" fill="{BLACK}"/>',
        f'  <path class="pump-spring anim" d="M{spring_x0:g} {AXIS_Y:g} {zigzag} L{spring_x0 + spring_rest:.1f} '
        f'{AXIS_Y:g}" fill="none" stroke="{BLACK}" stroke-width="9" stroke-linejoin="round" '
        'vector-effect="non-scaling-stroke"/>',
        f'  <g class="pump-head anim"><rect x="{-HEAD_W:g}" y="{-BORE / 2 + 4:g}" width="{HEAD_W:g}" '
        f'height="{BORE - 8:g}" rx="6" fill="{BLACK}"/></g>',
        f'  <g class="pump-rod anim"><rect x="-6" y="-9" width="{ROD_L + 12:g}" height="18" rx="9" '
        f'fill="{BLACK}"/><circle r="15" fill="{BG}"/><circle r="7" fill="{BLACK}"/></g>',
        f'  <g class="pump-pin anim"><circle r="17" fill="{BG}"/><circle r="8" fill="{BLACK}"/></g>',
        f'  <rect x="{gx - 7:g}" y="{gy:g}" width="14" height="{top - gy:g}" fill="{BLACK}"/>',
        f'  <circle cx="{gx:g}" cy="{gy:g}" r="48" fill="{BLACK}"/>',
        f'  <circle cx="{gx:g}" cy="{gy:g}" r="36" fill="{BG}"/>',
        f'  <path class="pump-needle anim" d="M{gx - 4:g} {gy:g} L{gx:g} {gy - 30:g} L{gx + 4:g} {gy:g} Z" '
        f'fill="{BLACK}"/>',
        f'  <circle cx="{gx:g}" cy="{gy:g}" r="6" fill="{BLACK}"/>',
        f'  <rect x="{CYL_X0 + 60:g}" y="{top - 70:g}" width="26" height="70" fill="{BLACK}"/>',
        f'  <circle class="pump-puff anim" cx="{CYL_X0 + 73:g}" cy="{top - 95:g}" r="20" fill="{PUFF}"/>',
        f'  <circle class="pump-puff anim late" cx="{CYL_X0 + 83:g}" cy="{top - 105:g}" r="14" fill="{PUFF}"/>',
        "</g>",
    ]
    return css, svg


# ---------------------------------------------------------------- blocks


def build_css() -> list[str]:
    """
    The machine's CSS: shared animation settings, then each part's rules.

    Returns:
        list[str]: CSS lines, without indentation.
    """
    pump_css, _ = pump()
    css = [
        "/* Loading-screen machine (#1382), written by .github/scripts/build_loading_machine.py */",
        ".machine * { transform-box: view-box; }",
        f".machine .anim {{ animation-duration: {PERIOD:g}s; animation-timing-function: linear; "
        "animation-iteration-count: infinite; }",
        *pump_css,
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
    return ['<g class="machine">', *(f"  {line}" for line in pump_svg), "</g>"]


BLOCKS: dict[str, Callable[[], list[str]]] = {
    "css": build_css,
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
            f"separate transform properties need Chrome/Edge 104+: {sorted(set(separate))}"
        )


def render(page: str) -> str:
    """
    Rewrite the three marked blocks of a page.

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
            rf"(?P<head>[ \t]*{re.escape(start)}\n)(?P<body>.*?)(?P<tail>[ \t]*{re.escape(end)})",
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
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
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
                f"{path} is out of date: run python .github/scripts/build_loading_machine.py",
                file=sys.stderr,
            )
        return 1 if stale else 0
    for path, fresh in stale.items():
        path.write_text(fresh, encoding="utf-8", newline="\n")
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
