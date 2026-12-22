# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# .github/scripts/loading_machine/spit.py

"""
Godot's jaw and the crates he spits into the hopper (#1386).

Once per gear turn (SPIT_EVERY, 6 s) the logo's lower jaw drops open and crates
fly out of the mouth, SPIT_GAP apart, past the side of the face and into the top
of the hopper (#1392). A spit has as many crates as the hopper's gate drops until
the next one (``crates_per_spit()``), so what goes in is what comes out.

A crate's cycle starts as it leaves the mouth. It lands behind the hopper's front
and stays there, out of sight, until the cycle starts again, so it never appears
or vanishes in view and nothing but ``transform`` is animated.

The jaw is a path of the logo itself: ``jaw_svg()`` writes it back between its own
markers with a class added, and nothing else in the logo changes.

``check_spit()`` stops the generator if the timing or the layout breaks these
rules.
"""

from __future__ import annotations

import math

from .crates import (
    BIN_H,
    BIN_HALF,
    CRATE_TURN,
    FUNNEL_H,
    GATE_Y,
    HOPPER_X,
    Point,
    crate_corners,
    crate_shape,
    stop,
)
from .style import BG, PERIOD
from .tear import TEAR_PERIOD

# ---------------------------------------------------------------- jaw

JAW_PATH = (
    "m295.00412 263.89328-1.58489 22.71014c-.19086 2.73715-2.36814 4.91584-5.1052"
    "9 5.11236l-54.50971 3.88941c-.1329.01-.2658.0141-.39728.0141-2.70888.0-5.045"
    "92-1.98783-5.44603-4.70801l-3.12595-21.19877h-44.47726l-3.12595 21.19877c-.4"
    "1991 2.85308-2.97043 4.90453-5.84331 4.69387l-54.50971-3.88941c-2.73715-.196"
    "52-4.91442-2.37521-5.10529-5.11236l-1.58489-22.71014-46.015498-4.43656c.0212"
    "1 4.94553.08483 10.36328.08483 11.44202.0 48.59854 61.649488 71.95763 138.24"
    "4428 72.22625h.0933.0947c76.59494-.26862 138.22322-23.62771 138.22322-72.226"
    "25.0-1.09853.0664-6.49366.0891-11.44202z"
)
"""The logo's lower jaw: its path data, exactly as in the logo."""

JAW_DROP = 20.0
"""How far the jaw drops, in the logo's units (about 21 px)."""

JAW_OPENS, JAW_OPEN, JAW_SHUTS, JAW_SHUT = 0.95, 1.08, 1.7, 1.85
"""
The jaw's timeline, in seconds into the spit's cycle: it starts to drop, is fully
open, starts to shut and is shut.
"""

TEAR_ON_JAW = (2.0, 3.15)
"""
When the oil tear (#1385) touches the jaw, in seconds into the tear's 12 s cycle.

Measured in Chromium on the real page: some point of the drop's outline is on the
jaw from 2.03 s to 3.12 s. The jaw must not move then.
"""

# ---------------------------------------------------------------- crates

SPIT_EVERY = PERIOD
"""Seconds between two spits: one gear turn (every 2 s and 4 s felt too busy)."""

SPIT_FIRST, SPIT_GAP = 1.02, 0.2
"""When the first crate leaves the mouth, and seconds between two crates of a spit."""

FLIGHT, RISE_TIME = 0.93, 0.1
"""Seconds a crate flies from the mouth into the hopper, and rises at the start."""

MOUTH = (-232.0, -440.0)
"""
The mouth's centre, in the gears ``<svg>``'s units, measured like the tear's points
(``TEAR_EYE`` in ``tear.py``): if either ``<svg>``'s size changes, measure it again.
"""

MOUTH_SCALE = 0.25
"""A crate's size as it leaves the mouth; it is full size at the top of its arc."""

RISE = 12.0
"""
How far a crate rises above the mouth's centre. The arc is low: it passes below
the tear, which hangs under the right eye, and then below the logo's "Game engine".
"""

LAND = (HOPPER_X + 10.0, GATE_Y - FUNNEL_H - BIN_H / 2)
"""
Where a crate ends: behind the bin's front, half way down. A little right of the
bin's middle, so the crate clears the bin's left edge on its way in.
"""

LOGO_TEXT = (587.0, -287.0)
"""The left and bottom edges of the logo's "Game engine", in the same units."""

LIP = 6.0
"""How far the bin's lip sticks out over its top and its sides (``hopper()``)."""

OUTLINE = 4.0
"""Grey outline of a crate, like the oil drop's, so it shows on the black face."""

EASE_UP = "cubic-bezier(0.3333, 0.6667, 0.6667, 1)"
EASE_DOWN = "cubic-bezier(0.3333, 0, 0.6667, 0.3333)"
"""Slowing down evenly on the way up, and speeding up evenly on the way down."""

# ---------------------------------------------------------------- motion and checks


def crates_per_spit() -> int:
    """
    Crates in one spit: as many as the gate drops until the next one.

    Returns:
        int: The number of crates.

    Raises:
        ValueError: The gate doesn't drop a whole number of crates per spit.
    """
    count = SPIT_EVERY / CRATE_TURN
    if round(count) < 1 or not math.isclose(count, round(count)):
        raise ValueError("the hopper must drop a whole number of crates per spit")
    return round(count)


def flight_at(s: float) -> tuple[float, float, float, float]:
    """
    A spat crate's place in the air.

    Args:
        s: Seconds since it left the mouth, 0 to FLIGHT.

    Returns:
        tuple[float, float, float, float]: Centre x, centre y, degrees turned and size
        (1 is full size).
    """
    top = MOUTH[1] - RISE
    x = MOUTH[0] + (LAND[0] - MOUTH[0]) * s / FLIGHT
    degrees = 360 * s / FLIGHT
    if s < RISE_TIME:
        u = s / RISE_TIME
        size = MOUTH_SCALE + (1 - MOUTH_SCALE) * u
        return x, top + RISE * (1 - u) ** 2, degrees, size
    u = (s - RISE_TIME) / (FLIGHT - RISE_TIME)
    return x, top + (LAND[1] - top) * u**2, degrees, 1.0


def flight_corners(s: float) -> list[Point]:
    """
    A spat crate's corners in the air, its outline included.

    Args:
        s: Seconds since it left the mouth, 0 to FLIGHT.

    Returns:
        list[Point]: Four corners, in order round the square.
    """
    x, y, degrees, size = flight_at(s)
    half = abs(crate_corners(0, 0, 0)[0][0])
    grow = size * (half + OUTLINE / 2) / half
    return [
        (x + (cx - x) * grow, y + (cy - y) * grow)
        for cx, cy in crate_corners(x, y, degrees)
    ]


def check_timing() -> None:
    """
    Stop if the spit's clock breaks a rule of #1386.

    The spits divide the 12 s scene, every crate leaves an open mouth and lands
    before the next spit, and the jaw is still while the tear is on it.

    Raises:
        ValueError: A rule is broken.
    """
    # First, as the checks below divide by them.
    if SPIT_EVERY <= 0 or CRATE_TURN <= 0:
        raise ValueError("SPIT_EVERY and CRATE_TURN must be above 0")
    spits = TEAR_PERIOD / SPIT_EVERY
    if round(spits) < 1 or not math.isclose(spits, round(spits)):
        raise ValueError("the spits must divide the 12 s scene")
    if not 0 <= JAW_OPENS < JAW_OPEN < JAW_SHUTS < JAW_SHUT <= SPIT_EVERY:
        raise ValueError("the jaw must open, then shut, within one spit's cycle")
    last = SPIT_FIRST + (crates_per_spit() - 1) * SPIT_GAP
    if not JAW_OPENS < SPIT_FIRST <= last <= JAW_SHUTS:
        raise ValueError("every crate must leave the mouth while the jaw is open")
    if not 0 < RISE_TIME < FLIGHT or last + FLIGHT > SPIT_EVERY:
        raise ValueError("every crate must land before the next spit")
    for k in range(round(spits)):
        start, end = k * SPIT_EVERY + JAW_OPENS, k * SPIT_EVERY + JAW_SHUT
        if start < TEAR_ON_JAW[1] and TEAR_ON_JAW[0] < end:
            raise ValueError("the jaw moves while the tear is on it")


def check_path() -> None:
    """
    Stop if a crate's way into the hopper breaks a rule of #1386.

    Checked every 5 ms: it passes below the logo's text and goes in through the
    bin's open top, not its side; it ends fully behind the bin's front.

    Raises:
        ValueError: A rule is broken.
    """
    top = GATE_Y - FUNNEL_H - BIN_H
    left, right = HOPPER_X - BIN_HALF, HOPPER_X + BIN_HALF
    steps = round(FLIGHT / 0.005)
    if steps < 1:
        raise ValueError("a crate's flight is too short to check")
    for k in range(steps + 1):
        s = FLIGHT * k / steps
        xs, ys = zip(*flight_corners(s))
        if max(xs) > LOGO_TEXT[0] and min(ys) < LOGO_TEXT[1]:
            raise ValueError(f"a crate crosses the logo's text {s:.3f} s into its way")
        if max(ys) > top - LIP and not (left - LIP < min(xs) and max(xs) < right + LIP):
            raise ValueError(f"a crate hits the hopper's side {s:.3f} s into its way")
    xs, ys = zip(*flight_corners(FLIGHT))
    if not (
        left < min(xs)
        and max(xs) < right
        and top < min(ys)
        and max(ys) < GATE_Y - FUNNEL_H
    ):
        raise ValueError("a crate must end hidden behind the hopper's front")


# ---------------------------------------------------------------- CSS and SVG


def jaw_svg() -> list[str]:
    """
    The logo's jaw path, with the class that moves it.

    Returns:
        list[str]: One line.
    """
    return [f'<path class="godot-jaw" d="{JAW_PATH}"/>']


def spit_css() -> list[str]:
    """
    The jaw's and the spat crates' CSS rules.

    A crate's way is split over nested groups: ``spat-across`` moves sideways at a
    steady speed, ``spat-rise`` up and down, and ``spat-tumble`` turns the crate
    once and grows it.

    Returns:
        list[str]: CSS rules, one per line.
    """
    top, landed = stop(RISE_TIME, SPIT_EVERY), stop(FLIGHT, SPIT_EVERY)
    shut, dropped = "translate(0px, 0px)", f"translate(0px, {JAW_DROP:g}px)"
    return [
        (
            f"@keyframes godot-jaw {{ 0% {{ transform: {shut}; }}"
            f" {stop(JAW_OPENS, SPIT_EVERY)} {{ transform: {shut};"
            " animation-timing-function: ease-out; }"
            f" {stop(JAW_OPEN, SPIT_EVERY)},"
            f" {stop(JAW_SHUTS, SPIT_EVERY)} {{ transform: {dropped}; }}"
            f" {stop(JAW_SHUT, SPIT_EVERY)}, 100% {{ transform: {shut}; }} }}"
        ),
        f".godot-jaw {{ animation: godot-jaw {SPIT_EVERY:g}s linear infinite; }}",
        (
            f"@keyframes spat-across {{ 0% {{ transform: translate({MOUTH[0]:g}px,"
            f" 0px); }} {landed}, 100% {{ transform: translate({LAND[0]:g}px, 0px);"
            " } }"
        ),
        (
            f"@keyframes spat-rise {{ 0% {{ transform: translate(0px, {MOUTH[1]:g}px);"
            f" animation-timing-function: {EASE_UP}; }} {top} {{ transform:"
            f" translate(0px, {MOUTH[1] - RISE:g}px); animation-timing-function:"
            f" {EASE_DOWN}; }} {landed}, 100% {{ transform: translate(0px,"
            f" {LAND[1]:g}px); }} }}"
        ),
        (
            f"@keyframes spat-tumble {{ 0% {{ transform: rotate(0deg)"
            f" scale({MOUTH_SCALE:g}); }} {top} {{ transform:"
            f" rotate({360 * RISE_TIME / FLIGHT:.2f}deg) scale(1); }} {landed}, 100%"
            " { transform: rotate(360deg) scale(1); } }"
        ),
        f".machine .anim.spit {{ animation-duration: {SPIT_EVERY:g}s; }}",
        *(
            f".{name} {{ animation-name: {name}; }}"
            for name in ("spat-across", "spat-rise", "spat-tumble")
        ),
        # The cycle starts as a crate leaves the mouth. Less a whole cycle, so when
        # the page opens every crate is already waiting in the hopper, out of sight.
        *(
            f".spat-crate.c{n} .anim {{ animation-delay:"
            f" {SPIT_FIRST + (n - 1) * SPIT_GAP - SPIT_EVERY:.2f}s; }}"
            for n in range(1, crates_per_spit() + 1)
        ),
    ]


def spit() -> tuple[list[str], list[str]]:
    """
    Godot's jaw and the crates he spits into the hopper (#1386).

    Returns:
        tuple[list[str], list[str]]: CSS rules, and the spat crates' SVG lines,
        drawn behind the hopper's front and over the logo. The jaw itself is
        ``jaw_svg()``, drawn in the logo.
    """
    check_timing()
    check_path()
    # Without animations each crate stays in the hopper, out of sight.
    across, rise = f"translate({LAND[0]:g} 0)", f"translate(0 {LAND[1]:g})"
    x0, y0 = crate_corners(0, 0, 0)[0]
    outline = (
        f'<rect x="{x0:g}" y="{y0:g}" width="{-2 * x0:g}" height="{-2 * y0:g}"'
        f' fill="none" stroke="{BG}" stroke-width="{OUTLINE:g}"/>'
    )
    svg = [
        '<g class="spit-crates">',
        *(
            f'  <g class="spat-crate c{n}"><g class="spat-across anim spit"'
            f' transform="{across}"><g class="spat-rise anim spit"'
            f' transform="{rise}"><g class="spat-tumble anim spit">{crate_shape()}'
            f"{outline}</g></g></g></g>"
            for n in range(1, crates_per_spit() + 1)
        ),
        "</g>",
    ]
    return spit_css(), svg
