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

* #1383: a pump worked by a crank pin on gear 1 (more steam puffs added in
  #1385);
* #1384: a conveyor under gear 5, driven by gear 5 through a crossed drive
  belt. Both belts loop on a whole number of mark pairs, so their marks show no
  seam where the path starts and ends;
* #1385: an oil tear from Godot's right eye onto gear 1, once every 12 s (two
  gear turns), the only part on a 12 s clock.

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

STEAM = (
    (-6.0, -12.0, 24.0, 0.7),
    (8.0, -20.0, 18.0, 1.05),
    (-10.0, -4.0, 22.0, 1.4),
    (10.0, -16.0, 16.0, 1.75),
)
"""
More steam puffs from the chimney, after the first two: each one's offset from
the chimney's centre line and top puff (x, y), radius, and how many seconds
earlier in the stroke it starts. They rise and fade like the first two
(``pump-puff``), so each stroke puts out a small cloud.
"""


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
        ".pump-steam { animation-name: pump-puff; transform-box: fill-box; transform-origin: center; }",
        *(
            f".pump-steam.s{number} {{ animation-delay: {-early:g}s; }}"
            for number, (*_, early) in enumerate(STEAM, start=1)
        ),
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
        *(
            f'  <circle class="pump-steam anim s{number}" cx="{CYL_X0 + 73 + dx:g}" cy="{top - 95 + dy:g}" '
            f'r="{r:g}" fill="{PUFF}"/>'
            for number, (dx, dy, r, _) in enumerate(STEAM, start=1)
        ),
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


# ---------------------------------------------------------------- oil tear

TEAR_PERIOD = 2 * PERIOD
"""
Seconds per tear (12 s): one tear every two gear turns. It is the longest cycle
in the machine, so the whole scene repeats every 12 s.
"""

TEAR_EYE = (-24.0, -610.0)
TEAR_DRIP = (204.0, -296.0)
TEAR_LAND = (204.0, 150.0)
"""
Where the tear forms (the drop's tip, on the grey ring of Godot's right eye, at
7 o'clock, half way across the ring; the drop hangs below it), where it drips
(the drop's origin, on the face's lower edge above gear 1) and where it lands
(the top of gear 1), in the gears ``<svg>``'s units.

The logo is drawn in its own ``<svg>``, so the tear can't be placed in the
logo's units. Both ``<svg>``s are centred in ``#loading`` and stacked, the logo
1024 x 414 px and the gears ``<svg>`` WIDTH (829) px wide, both fixed: so the eye
sits at a fixed point in the gears ``<svg>``'s units, above its top edge (it has
``overflow: visible``). The points were measured in Chromium at 1280 x 720 on
the real page: screenshots of the logo alone and of the gears alone, with each
pixel mapped to these units through the gears ``<svg>``'s box and ``viewBox``.
The start is the middle of the grey ring (between the pupil, radius 20.47 in the
logo's units, and the face's eye hole, radius 30.84) on the line from the hole's
centre at 7 o'clock, mapped the same way.
If either size changes, measure them again;
``test_oil_tear_follows_the_face_onto_gear_1`` fails before the drop misses.
Neither ``<svg>`` may shrink in a short window (``flex-shrink: 0``, in
``build_css()``): the logo would get smaller and the drop would form on the
forehead. In such a window the bottom is cut off; the top stays in view.
"""

TEAR_DROP = "M0 -48 C11 -25 28 -4 28 14 A28 28 0 0 1 -28 14 C-28 -4 -11 -25 0 -48 Z"
"""The drop, 56 x 90 units (about 16 x 26 px), drawn round its own origin."""

TEAR_TIP = 48.0
"""
How far the drop's tip is above its origin (its path starts at ``M0 -48``). The
drop is scaled about its origin, so to keep the tip still while the drop grows
or stretches, the origin is moved TEAR_TIP x the y scale below the tip.
"""

TEAR_SHINE = (-11.0, 7.0, 5.5, 10.0)
"""The drop's shine: an ellipse's centre and radii, in the drop's units."""

TEAR_OUTLINE = 4.0
"""Grey outline of the drop and the droplets, so they show on the black face."""

TEAR_FORMED, TEAR_RUN, TEAR_HANG, TEAR_FALL, TEAR_HIT = 0.8, 1.2, 2.6, 2.9, 3.35
"""
The tear's timeline, in seconds into its cycle: it grows under the eye until
TEAR_FORMED, waits, runs down the cheek from TEAR_RUN, speeding up evenly all
the way (RUN_STEPS), hangs at the face's edge
and stretches from TEAR_HANG, falls from TEAR_FALL and lands at TEAR_HIT.
"""

TEAR_FLATTEN = 0.06
"""Seconds the drop takes to flatten and vanish when it lands."""

RUN_STEPS = 28
"""
Keyframes for the run down the cheek (one every 0.05 s). The run is computed:
it speeds up evenly the whole way from rest, along one smooth curve. A single
ease-in stop would end half way, at the curve's midpoint, and the drop would
suddenly slow down there (Sourcery, #1397).
"""

SPLASH_TIME = 0.55
"""Seconds the splash droplets fly and fade."""

SPLASH = (
    (-80.0, -55.0, 11.0),
    (-35.0, -100.0, 10.0),
    (30.0, -105.0, 10.0),
    (80.0, -65.0, 11.0),
    (105.0, -15.0, 8.0),
)
"""Splash droplets: where each flies to from the landing spot, and its radius."""

EASE_IN = "cubic-bezier(0.55, 0, 1, 0.45)"
"""Speeding up: falling onto gear 1."""

EASE_OUT = "cubic-bezier(0.2, 0.8, 0.4, 1)"
"""Slowing down: the splash droplets."""


def tear_stop(seconds: float) -> str:
    """
    A keyframe selector for a time in the tear's cycle.

    Args:
        seconds: Seconds into the 12 s cycle.

    Returns:
        str: The stop, e.g. ``27.917%``.
    """
    return f"{100 * seconds / TEAR_PERIOD:.3f}%"


def tear() -> tuple[list[str], list[str]]:
    """
    The oil tear: a drop from Godot's right eye onto gear 1, and its splash.

    One tear per TEAR_PERIOD. The drop is black, as it is oil, with a grey
    outline and shine so it shows on the black face. It is drawn last, over the
    face and the gears; the logo itself is not changed.

    Returns:
        tuple[list[str], list[str]]: CSS rules and SVG lines.
    """
    (ex, ey), (dx, dy), (lx, ly) = TEAR_EYE, TEAR_DRIP, TEAR_LAND
    # The run starts with the drop hanging below its tip under the eye, and
    # passes half way down the cheek a little to the right: a slight curve,
    # like the face. The control point makes the curve go through that point.
    sx0, sy0 = ex, ey + TEAR_TIP
    mx, my = (sx0 + dx) / 2 + 18, (sy0 + dy) / 2
    cx, cy = 2 * mx - (sx0 + dx) / 2, 2 * my - (sy0 + dy) / 2

    def at(x: float, y: float, sx: float, sy: float) -> str:
        return f"transform: translate({x:g}px, {y:g}px) scale({sx:g}, {sy:g});"

    def hung(x: float, tip_y: float, sx: float, sy: float) -> str:
        # The tip stays at tip_y however the drop is scaled. Between two stops
        # both the origin and the scale change linearly, so it stays there in
        # between too.
        return at(x, tip_y + TEAR_TIP * sy, sx, sy)

    def running(t: float) -> str:
        # Even speed-up from rest: the share of the curve covered grows with
        # the square of the time. It stretches most half way.
        u = ((t - TEAR_RUN) / (TEAR_HANG - TEAR_RUN)) ** 2
        x = (1 - u) ** 2 * sx0 + 2 * (1 - u) * u * cx + u**2 * dx
        y = (1 - u) ** 2 * sy0 + 2 * (1 - u) * u * cy + u**2 * dy
        return at(round(x, 2), round(y, 2), 1, round(1 + 0.4 * u * (1 - u), 4))

    run = " ".join(
        f"{tear_stop(t)} {{ {running(t)} }}"
        for t in (
            TEAR_RUN + (TEAR_HANG - TEAR_RUN) * k / RUN_STEPS
            for k in range(1, RUN_STEPS)
        )
    )
    landed = TEAR_HIT + TEAR_FLATTEN
    drop = (
        "@keyframes tear-drop { "
        f"0% {{ {hung(ex, ey, 0, 0)} opacity: 1; }} "
        f"{tear_stop(TEAR_FORMED)} {{ {hung(ex, ey, 1, 1)} }} "
        f"{tear_stop(TEAR_RUN)} {{ {hung(ex, ey, 1, 1)} }} "
        f"{run} "
        f"{tear_stop(TEAR_HANG)} {{ {at(dx, dy, 1, 1)} }} "
        # It hangs from the face's edge by its tip while it stretches.
        f"{tear_stop(TEAR_FALL)} {{ {hung(dx, dy - TEAR_TIP, 0.9, 1.3)} animation-timing-function: {EASE_IN}; }} "
        f"{tear_stop(TEAR_HIT)} {{ {at(lx, ly, 0.8, 1.4)} opacity: 1; }} "
        f"{tear_stop(landed)} {{ {at(lx, ly, 1.6, 0.3)} opacity: 0; }} "
        f"100% {{ {at(lx, ly, 0, 0)} opacity: 0; }} }}"
    )
    css = [
        drop,
        f".machine .anim.tear {{ animation-duration: {TEAR_PERIOD:g}s; }}",
        ".tear-drop { animation-name: tear-drop; }",
    ]
    burst = TEAR_HIT + 0.01
    for number, (fx, fy, _) in enumerate(SPLASH, start=1):
        css += [
            f"@keyframes tear-splash-{number} {{ "
            f"0%, {tear_stop(TEAR_HIT)} {{ transform: translate(0px, 0px); opacity: 0; }} "
            f"{tear_stop(burst)} {{ transform: translate(0px, 0px); opacity: 1; "
            f"animation-timing-function: {EASE_OUT}; }} "
            f"{tear_stop(TEAR_HIT + SPLASH_TIME)}, 100% {{ "
            f"transform: translate({fx:g}px, {fy:g}px); opacity: 0; }} }}",
            f".tear-splash.s{number} {{ animation-name: tear-splash-{number}; }}",
        ]

    outline = f'stroke="{BG}" stroke-width="{TEAR_OUTLINE:g}"'
    sx, sy, srx, sry = TEAR_SHINE
    svg = [
        '<g class="oil-tear">',
        *(
            f'  <circle class="tear-splash s{number} anim tear" cx="{lx:g}" cy="{ly:g}" r="{r:g}" '
            f'fill="{BLACK}" {outline}/>'
            for number, (_, _, r) in enumerate(SPLASH, start=1)
        ),
        f'  <g class="tear-drop anim tear"><path d="{TEAR_DROP}" fill="{BLACK}" {outline} '
        f'stroke-linejoin="round"/><ellipse cx="{sx:g}" cy="{sy:g}" rx="{srx:g}" ry="{sry:g}" '
        f'fill="{BG}"/></g>',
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
    tear_css, _ = tear()
    css = [
        "/* Loading-screen machine (#1382), written by .github/scripts/build_loading_machine.py */",
        ".machine * { transform-box: view-box; }",
        f".machine .anim {{ animation-duration: {PERIOD:g}s; animation-timing-function: linear; "
        "animation-iteration-count: infinite; }",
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
    _, tear_svg = tear()
    return [
        '<g class="machine">',
        # The tear goes last, so it is drawn over the face and the gears.
        *(f"  {line}" for line in (*pump_svg, *conveyor_svg, *tear_svg)),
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
