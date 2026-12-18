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

Parts so far:

* #1383: a pump worked by a crank pin on gear 1;
* #1384: a conveyor under gear 5, driven by gear 5 through a crossed drive
  belt. Both belts loop on a whole number of mark pairs, so their marks show no
  seam where the path starts and ends.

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

G5 = (1100.5, 653.0, 92.2)
"""Gear 5's centre and tip radius in ``viewBox`` units. It turns counter-clockwise on screen."""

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


# ---------------------------------------------------------------- conveyor

BELT_SPEED = 2 * math.pi * G5[2] / PERIOD
"""Conveyor belt speed (units/s): gear 5's tip speed, as its bottom teeth rest on the belt."""

ROLLER_TURNS = 3
"""Conveyor roller turns per gear turn."""

ROLLER_R = G5[2] / ROLLER_TURNS
"""Roller radius: its rim moves at the belt speed when it turns ROLLER_TURNS times per gear turn."""

BELT_T = 16.0
"""Conveyor belt thickness."""

BELT_TOP = G5[1] + G5[2]
"""The belt's top face, level with gear 5's bottom tip."""

ROLLER_Y = BELT_TOP + BELT_T + ROLLER_R
"""Roller centres' y: the belt's inner face rests on the rollers."""

BELT_MID_R = ROLLER_R + BELT_T / 2
"""Radius of the belt's centre line round a roller."""

BELT_PAIRS = 8
"""Belt mark pairs (mark and gap) that pass a point per gear turn."""

BELT_PATTERN = BELT_SPEED * PERIOD / BELT_PAIRS
"""Length of one mark and one gap on the conveyor belt."""

GROUND = 932.0
"""Ground line the conveyor's legs and base stand on (the carts' rails go on it in #1390)."""

PULLEY_GEAR = 45.0
"""Drive pulley on gear 5's axle, turning with gear 5."""

PULLEY_ROLLER = PULLEY_GEAR / ROLLER_TURNS
"""Drive pulley on the left roller: a third of gear 5's, so the drive belt runs at one speed."""

DRIVE_PAIRS = 5
"""Drive belt mark pairs that pass a point per gear turn."""

DRIVE_PATTERN = 2 * math.pi * PULLEY_GEAR / DRIVE_PAIRS
"""Length of one mark and one gap on the drive belt."""

X_LEFT_NOMINAL, X_RIGHT_NOMINAL = 1060.0, 1700.0
"""
Where the rollers would go. Each moves to the nearest spot where its belt is a
whole number of mark pairs long, so the marks don't jump where the path closes.
"""


def crossed_belt_length(distance: float) -> float:
    """
    Length of a crossed belt round the two drive pulleys.

    Each pulley is wrapped by pi + 2 * asin((R1 + R2) / distance), and the two
    straight runs are internal tangents.

    Args:
        distance: Distance between the pulley centres.

    Returns:
        float: The belt's length.
    """
    radii = PULLEY_GEAR + PULLEY_ROLLER
    straight = math.sqrt(distance**2 - radii**2)
    return 2 * straight + radii * (math.pi + 2 * math.asin(radii / distance))


def place_left_roller() -> float:
    """
    The left roller's x: near X_LEFT_NOMINAL, with a whole-pairs drive belt.

    The belt grows with the distance between the pulleys, so the distance for
    the nearest whole number of mark pairs is found by bisection.

    Returns:
        float: The left roller's centre x.

    Raises:
        ValueError: No whole number of pairs fits left of gear 5.
    """
    drop = ROLLER_Y - G5[1]
    nominal = math.hypot(X_LEFT_NOMINAL - G5[0], drop)
    target = round(crossed_belt_length(nominal) / DRIVE_PATTERN) * DRIVE_PATTERN
    low, high = max(drop, PULLEY_GEAR + PULLEY_ROLLER), 2 * nominal
    if not crossed_belt_length(low) <= target <= crossed_belt_length(high):
        raise ValueError("the drive belt can't loop on whole mark pairs left of gear 5")
    for _ in range(80):
        middle = (low + high) / 2
        if crossed_belt_length(middle) < target:
            low = middle
        else:
            high = middle
    return G5[0] - math.sqrt(low**2 - drop**2)


X_LEFT = place_left_roller()
"""Left roller centre x; the drive belt turns it."""


def place_right_roller() -> float:
    """
    The right roller's x: near X_RIGHT_NOMINAL, with a whole-pairs conveyor belt.

    Returns:
        float: The right roller's centre x.
    """
    wrap = 2 * math.pi * BELT_MID_R
    loop = 2 * (X_RIGHT_NOMINAL - X_LEFT) + wrap
    return X_LEFT + (round(loop / BELT_PATTERN) * BELT_PATTERN - wrap) / 2


X_RIGHT = place_right_roller()
"""Right roller centre x; it turns with the belt."""


def conveyor_belt() -> tuple[str, float]:
    """
    The conveyor belt's centre line, in the direction the belt runs.

    It runs right along the top, down round the right roller, left along the
    bottom and up round the left roller: clockwise on screen, like the rollers.

    Returns:
        tuple[str, float]: SVG path data and the loop's length.
    """
    top, bottom = ROLLER_Y - BELT_MID_R, ROLLER_Y + BELT_MID_R
    r = f"{BELT_MID_R:.2f}"
    path = (
        f"M{X_LEFT:.2f} {top:.2f} L{X_RIGHT:.2f} {top:.2f} "
        f"A{r} {r} 0 0 1 {X_RIGHT:.2f} {bottom:.2f} L{X_LEFT:.2f} {bottom:.2f} "
        f"A{r} {r} 0 0 1 {X_LEFT:.2f} {top:.2f} Z"
    )
    return path, 2 * (X_RIGHT - X_LEFT) + 2 * math.pi * BELT_MID_R


def drive_belt() -> tuple[str, float]:
    """
    The crossed drive belt's centre line, in the direction the belt runs.

    It leaves gear 5's pulley along one internal tangent, wraps the roller's
    pulley clockwise on screen (a rising angle, sweep flag 1), comes back along
    the other tangent and wraps gear 5's pulley counter-clockwise (a falling
    angle, sweep flag 0). Crossing the runs is what turns the roller the other
    way to gear 5.

    Returns:
        tuple[str, float]: SVG path data and the loop's length.
    """
    (gx, gy), (rx, ry) = G5[:2], (X_LEFT, ROLLER_Y)
    alpha = math.atan2(ry - gy, rx - gx)
    beta = math.acos((PULLEY_GEAR + PULLEY_ROLLER) / math.hypot(rx - gx, ry - gy))

    def on_gear(angle: float) -> tuple[float, float]:
        return gx + PULLEY_GEAR * math.cos(angle), gy + PULLEY_GEAR * math.sin(angle)

    def on_roller(angle: float) -> tuple[float, float]:
        # Internal tangents touch the two pulleys on opposite sides.
        angle += math.pi
        return rx + PULLEY_ROLLER * math.cos(angle), ry + PULLEY_ROLLER * math.sin(
            angle
        )

    # Gear 5 turns with a falling angle: a point at angle a moves along (sin a, -cos a).
    # The belt leaves gear 5 on the tangent it moves along, towards the roller.
    leave = next(
        a
        for a in (alpha + beta, alpha - beta)
        if (on_roller(a)[0] - on_gear(a)[0]) * math.sin(a)
        - (on_roller(a)[1] - on_gear(a)[1]) * math.cos(a)
        > 0
    )
    back = 2 * alpha - leave
    wrap = (back - leave) % (2 * math.pi)
    large = int(wrap > math.pi)
    (p1x, p1y), (q1x, q1y) = on_gear(leave), on_roller(leave)
    (q2x, q2y), (p2x, p2y) = on_roller(back), on_gear(back)
    path = (
        f"M{p1x:.2f} {p1y:.2f} L{q1x:.2f} {q1y:.2f} "
        f"A{PULLEY_ROLLER:g} {PULLEY_ROLLER:g} 0 {large} 1 {q2x:.2f} {q2y:.2f} "
        f"L{p2x:.2f} {p2y:.2f} "
        f"A{PULLEY_GEAR:g} {PULLEY_GEAR:g} 0 {large} 0 {p1x:.2f} {p1y:.2f} Z"
    )
    run = math.hypot(q1x - p1x, q1y - p1y)
    return path, 2 * run + wrap * (PULLEY_GEAR + PULLEY_ROLLER)


def turning(cls: str, cx: float, cy: float, r: float, parts: str = "") -> str:
    """
    A black wheel with a grey ring and a grey notch, so it is seen to turn.

    Args:
        cls: Classes of the group that turns.
        cx: Centre x.
        cy: Centre y.
        r: Radius.
        parts: More SVG drawn in the group, over the wheel (it turns with it).

    Returns:
        str: One ``<g>`` element.
    """
    return (
        f'<g class="{cls}"><circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r:.2f}" fill="{BLACK}"/>'
        f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r * 0.55:.2f}" fill="{BG}"/>'
        f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r * 0.25:.2f}" fill="{BLACK}"/>'
        f'<rect x="{cx - 3:.2f}" y="{cy - r * 0.55:.2f}" width="6" height="{r * 0.3:.2f}" '
        f'fill="{BLACK}"/>{parts}</g>'
    )


def conveyor() -> tuple[list[str], list[str]]:
    """
    The conveyor under gear 5 and the crossed drive belt that turns it.

    Everything runs on the gears' 6 s clock: the rollers turn ROLLER_TURNS times
    per gear turn and each belt's marks move a whole number of pairs, so every
    part is back where it started after one gear turn.

    Returns:
        tuple[list[str], list[str]]: CSS rules and SVG lines.
    """
    belt, _ = conveyor_belt()
    drive, _ = drive_belt()
    css = [
        "@keyframes belt-run { 0% { stroke-dashoffset: 0px; } "
        f"100% {{ stroke-dashoffset: {-BELT_SPEED * PERIOD:.4f}px; }} }}",
        "@keyframes roller-turn { 0% { transform: rotate(0deg); } "
        f"100% {{ transform: rotate({360 * ROLLER_TURNS}deg); }} }}",
        "@keyframes drive-run { 0% { stroke-dashoffset: 0px; } "
        f"100% {{ stroke-dashoffset: {-2 * math.pi * PULLEY_GEAR:.4f}px; }} }}",
        "@keyframes drive-pulley { 0% { transform: rotate(0deg); } "
        "100% { transform: rotate(-360deg); } }",
        ".belt-marks { animation-name: belt-run; }",
        ".conveyor-roller { animation-name: roller-turn; }",
        f".conveyor-roller.left {{ transform-origin: {X_LEFT:.2f}px {ROLLER_Y:.2f}px; }}",
        f".conveyor-roller.right {{ transform-origin: {X_RIGHT:.2f}px {ROLLER_Y:.2f}px; }}",
        ".drive-marks { animation-name: drive-run; }",
        f".drive-pulley {{ animation-name: drive-pulley; transform-origin: {G5[0]:g}px {G5[1]:g}px; }}",
    ]
    mark = BELT_PATTERN / 2
    drive_mark = DRIVE_PATTERN / 2
    roller_pulley = f'<circle cx="{X_LEFT:.2f}" cy="{ROLLER_Y:.2f}" r="{PULLEY_ROLLER:g}" fill="{BLACK}"/>'
    svg = [
        '<g class="conveyor">',
        f'  <path d="M{X_LEFT:.2f} {ROLLER_Y:.2f} L{X_LEFT - 40:.2f} {GROUND - 7:g} '
        f'M{X_RIGHT:.2f} {ROLLER_Y:.2f} L{X_RIGHT + 30:.2f} {GROUND - 7:g}" fill="none" '
        f'stroke="{BLACK}" stroke-width="14"/>',
        f'  <rect x="{X_LEFT - 70:.2f}" y="{GROUND - 14:g}" width="{X_RIGHT - X_LEFT + 130:.2f}" '
        f'height="14" rx="7" fill="{BLACK}"/>',
        f'  <path d="{belt}" fill="none" stroke="{BLACK}" stroke-width="{BELT_T:g}"/>',
        f'  <path class="belt-marks anim" d="{belt}" fill="none" stroke="{BG}" stroke-width="4" '
        f'stroke-dasharray="{mark:.4f} {mark:.4f}"/>',
        "  "
        + turning(
            "conveyor-roller left anim", X_LEFT, ROLLER_Y, ROLLER_R, roller_pulley
        ),
        "  " + turning("conveyor-roller right anim", X_RIGHT, ROLLER_Y, ROLLER_R),
        "</g>",
        '<g class="drive">',
        "  " + turning("drive-pulley anim", G5[0], G5[1], PULLEY_GEAR),
        f'  <path d="{drive}" fill="none" stroke="{BLACK}" stroke-width="24" stroke-linejoin="round"/>',
        f'  <path d="{drive}" fill="none" stroke="{BG}" stroke-width="16" stroke-linejoin="round"/>',
        f'  <path class="drive-marks anim" d="{drive}" fill="none" stroke="{BLACK}" stroke-width="8" '
        f'stroke-dasharray="{drive_mark:.4f} {drive_mark:.4f}"/>',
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
    conveyor_css, _ = conveyor()
    css = [
        "/* Loading-screen machine (#1382), written by .github/scripts/build_loading_machine.py */",
        ".machine * { transform-box: view-box; }",
        f".machine .anim {{ animation-duration: {PERIOD:g}s; animation-timing-function: linear; "
        "animation-iteration-count: infinite; }",
        *pump_css,
        *conveyor_css,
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
    return [
        '<g class="machine">',
        *(f"  {line}" for line in (*pump_svg, *conveyor_svg)),
        "</g>",
    ]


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
