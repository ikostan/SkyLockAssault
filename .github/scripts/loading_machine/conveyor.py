# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# .github/scripts/loading_machine/conveyor.py

"""The conveyor under gear 5 and the crossed drive belt that turns it (#1384)."""

from __future__ import annotations

import math

from .style import BG, BLACK, G5, GROUND, PERIOD

# ---------------------------------------------------------------- conveyor

BELT_SPEED = 2 * math.pi * G5[2] / PERIOD
"""
Conveyor belt speed (units/s): gear 5's tip speed, as its bottom teeth rest on the belt.
"""

ROLLER_TURNS = 3
"""Conveyor roller turns per gear turn."""

ROLLER_R = G5[2] / ROLLER_TURNS
"""
Roller radius: its rim moves at the belt speed when it turns ROLLER_TURNS times per gear
turn.
"""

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

PULLEY_GEAR = 45.0
"""Drive pulley on gear 5's axle, turning with gear 5."""

PULLEY_ROLLER = PULLEY_GEAR / ROLLER_TURNS
"""
Drive pulley on the left roller: a third of gear 5's, so the drive belt runs at one
speed.
"""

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
        f'<g class="{cls}"><circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r:.2f}"'
        f' fill="{BLACK}"/><circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r * 0.55:.2f}"'
        f' fill="{BG}"/><circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r * 0.25:.2f}"'
        f' fill="{BLACK}"/><rect x="{cx - 3:.2f}" y="{cy - r * 0.55:.2f}" width="6"'
        f' height="{r * 0.3:.2f}" fill="{BLACK}"/>{parts}</g>'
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
        (
            "@keyframes belt-run { 0% { stroke-dashoffset: 0px; } "
            f"100% {{ stroke-dashoffset: {-BELT_SPEED * PERIOD:.4f}px; }} }}"
        ),
        (
            "@keyframes roller-turn { 0% { transform: rotate(0deg); } "
            f"100% {{ transform: rotate({360 * ROLLER_TURNS}deg); }} }}"
        ),
        (
            "@keyframes drive-run { 0% { stroke-dashoffset: 0px; } "
            f"100% {{ stroke-dashoffset: {-2 * math.pi * PULLEY_GEAR:.4f}px; }} }}"
        ),
        (
            "@keyframes drive-pulley { 0% { transform: rotate(0deg); } "
            "100% { transform: rotate(-360deg); } }"
        ),
        ".belt-marks { animation-name: belt-run; }",
        ".conveyor-roller { animation-name: roller-turn; }",
        (
            f".conveyor-roller.left {{ transform-origin: {X_LEFT:.2f}px"
            f" {ROLLER_Y:.2f}px; }}"
        ),
        (
            f".conveyor-roller.right {{ transform-origin: {X_RIGHT:.2f}px"
            f" {ROLLER_Y:.2f}px; }}"
        ),
        ".drive-marks { animation-name: drive-run; }",
        (
            ".drive-pulley { animation-name: drive-pulley; transform-origin:"
            f" {G5[0]:g}px {G5[1]:g}px; }}"
        ),
    ]
    mark = BELT_PATTERN / 2
    drive_mark = DRIVE_PATTERN / 2
    roller_pulley = (
        f'<circle cx="{X_LEFT:.2f}" cy="{ROLLER_Y:.2f}" r="{PULLEY_ROLLER:g}"'
        f' fill="{BLACK}"/>'
    )
    svg = [
        '<g class="conveyor">',
        (
            f'  <path d="M{X_LEFT:.2f} {ROLLER_Y:.2f} L{X_LEFT - 40:.2f} {GROUND - 7:g}'
            f' M{X_RIGHT:.2f} {ROLLER_Y:.2f} L{X_RIGHT + 30:.2f} {GROUND - 7:g}"'
            f' fill="none" stroke="{BLACK}" stroke-width="14"/>'
        ),
        (
            f'  <rect x="{X_LEFT - 70:.2f}" y="{GROUND - 14:g}"'
            f' width="{X_RIGHT - X_LEFT + 130:.2f}" height="14" rx="7" fill="{BLACK}"/>'
        ),
        f'  <path d="{belt}" fill="none" stroke="{BLACK}" stroke-width="{BELT_T:g}"/>',
        (
            f'  <path class="belt-marks anim" d="{belt}" fill="none" stroke="{BG}"'
            f' stroke-width="4" stroke-dasharray="{mark:.4f} {mark:.4f}"/>'
        ),
        "  "
        + turning(
            "conveyor-roller left anim", X_LEFT, ROLLER_Y, ROLLER_R, roller_pulley
        ),
        "  " + turning("conveyor-roller right anim", X_RIGHT, ROLLER_Y, ROLLER_R),
        "</g>",
        '<g class="drive">',
        "  " + turning("drive-pulley anim", G5[0], G5[1], PULLEY_GEAR),
        (
            f'  <path d="{drive}" fill="none" stroke="{BLACK}" stroke-width="24"'
            ' stroke-linejoin="round"/>'
        ),
        (
            f'  <path d="{drive}" fill="none" stroke="{BG}" stroke-width="16"'
            ' stroke-linejoin="round"/>'
        ),
        (
            f'  <path class="drive-marks anim" d="{drive}" fill="none" stroke="{BLACK}"'
            f' stroke-width="8" stroke-dasharray="{drive_mark:.4f} {drive_mark:.4f}"/>'
        ),
        "</g>",
    ]
    return css, svg
