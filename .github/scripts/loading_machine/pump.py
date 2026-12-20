# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# .github/scripts/loading_machine/pump.py

"""The pump worked by a crank pin on gear 1, with its steam (#1383, #1385)."""

from __future__ import annotations

import math
from collections.abc import Callable

from .style import BG, BLACK, G1, PERIOD, PUFF

# ---------------------------------------------------------------- pump

STEPS = 48
"""Keyframes per turn for parts whose motion is computed (crank-slider)."""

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
        return (
            f"transform: translate({piston_x:.2f}px, {AXIS_Y:g}px)"
            f" rotate({angle:.3f}deg);"
        )

    def needle(t: float) -> str:
        pressure = (piston_max - crank(t)[2]) / (piston_max - piston_min)
        return f"transform: rotate({-60 + 120 * pressure:.2f}deg);"

    css = [
        keyframes(
            "pump-pin",
            lambda t: (
                f"transform: translate({crank(t)[0]:.2f}px, {crank(t)[1]:.2f}px);"
            ),
        ),
        keyframes("pump-rod", rod),
        keyframes(
            "pump-head",
            lambda t: f"transform: translate({crank(t)[2]:.2f}px, {AXIS_Y:g}px);",
        ),
        keyframes(
            "pump-spring",
            lambda t: (
                "transform:"
                f" scale({(crank(t)[2] - HEAD_W - spring_x0) / spring_rest:.4f}, 1);"
            ),
        ),
        keyframes("pump-needle", needle),
        (
            "@keyframes pump-puff { 0%, 55% { opacity: 0; transform: translate(0, 0)"
            " scale(0.4); } 62% { opacity: 0.9; } 100% { opacity: 0; transform:"
            " translate(10px, -120px) scale(1.6); } }"
        ),
        ".pump-pin { animation-name: pump-pin; }",
        ".pump-rod { animation-name: pump-rod; }",
        ".pump-head { animation-name: pump-head; }",
        (
            ".pump-spring { animation-name: pump-spring; transform-origin:"
            f" {spring_x0:g}px {AXIS_Y:g}px; }}"
        ),
        (
            f".pump-needle {{ animation-name: pump-needle; transform-origin: {gx:g}px"
            f" {gy:g}px; }}"
        ),
        (
            ".pump-puff { animation-name: pump-puff; transform-box: fill-box;"
            " transform-origin: center; }"
        ),
        ".pump-puff.late { animation-delay: -0.35s; }",
        (
            ".pump-steam { animation-name: pump-puff; transform-box: fill-box;"
            " transform-origin: center; }"
        ),
        *(
            f".pump-steam.s{number} {{ animation-delay: {-early:g}s; }}"
            for number, (*_, early) in enumerate(STEAM, start=1)
        ),
    ]

    zigzag = " ".join(
        f"L{spring_x0 + spring_rest / 7 * (k + 0.5):.1f}"
        f" {AXIS_Y + (BORE / 2 - 10) * (-1) ** k:.1f}"
        for k in range(7)
    )
    top = AXIS_Y - BORE / 2 - WALL
    svg = [
        '<g class="pump">',
        (
            f'  <path fill="{BLACK}" d="M{CYL_X0:g} {top:g} H{CYL_X1:g}'
            f" V{AXIS_Y - BORE / 2:g} H{CYL_X0 + WALL:g} V{AXIS_Y + BORE / 2:g}"
            f' H{CYL_X1:g} V{AXIS_Y + BORE / 2 + WALL:g} H{CYL_X0:g} Z"/>'
        ),
        (
            f'  <rect x="{CYL_X0 - 30:g}" y="{AXIS_Y + BORE / 2 + WALL:g}"'
            f' width="{CYL_X1 - CYL_X0 + 40:g}" height="18" rx="9" fill="{BLACK}"/>'
        ),
        (
            f'  <path class="pump-spring anim" d="M{spring_x0:g} {AXIS_Y:g} {zigzag}'
            f' L{spring_x0 + spring_rest:.1f} {AXIS_Y:g}" fill="none" stroke="{BLACK}"'
            ' stroke-width="9" stroke-linejoin="round"'
            ' vector-effect="non-scaling-stroke"/>'
        ),
        (
            f'  <g class="pump-head anim"><rect x="{-HEAD_W:g}" y="{-BORE / 2 + 4:g}"'
            f' width="{HEAD_W:g}" height="{BORE - 8:g}" rx="6" fill="{BLACK}"/></g>'
        ),
        (
            f'  <g class="pump-rod anim"><rect x="-6" y="-9" width="{ROD_L + 12:g}"'
            f' height="18" rx="9" fill="{BLACK}"/><circle r="15" fill="{BG}"/><circle'
            f' r="7" fill="{BLACK}"/></g>'
        ),
        (
            f'  <g class="pump-pin anim"><circle r="17" fill="{BG}"/><circle r="8"'
            f' fill="{BLACK}"/></g>'
        ),
        (
            f'  <rect x="{gx - 7:g}" y="{gy:g}" width="14" height="{top - gy:g}"'
            f' fill="{BLACK}"/>'
        ),
        f'  <circle cx="{gx:g}" cy="{gy:g}" r="48" fill="{BLACK}"/>',
        f'  <circle cx="{gx:g}" cy="{gy:g}" r="36" fill="{BG}"/>',
        (
            f'  <path class="pump-needle anim" d="M{gx - 4:g} {gy:g} L{gx:g}'
            f' {gy - 30:g} L{gx + 4:g} {gy:g} Z" fill="{BLACK}"/>'
        ),
        f'  <circle cx="{gx:g}" cy="{gy:g}" r="6" fill="{BLACK}"/>',
        (
            f'  <rect x="{CYL_X0 + 60:g}" y="{top - 70:g}" width="26" height="70"'
            f' fill="{BLACK}"/>'
        ),
        (
            f'  <circle class="pump-puff anim" cx="{CYL_X0 + 73:g}" cy="{top - 95:g}"'
            f' r="20" fill="{PUFF}"/>'
        ),
        (
            f'  <circle class="pump-puff anim late" cx="{CYL_X0 + 83:g}"'
            f' cy="{top - 105:g}" r="14" fill="{PUFF}"/>'
        ),
        *(
            f'  <circle class="pump-steam anim s{number}" cx="{CYL_X0 + 73 + dx:g}"'
            f' cy="{top - 95 + dy:g}" r="{r:g}" fill="{PUFF}"/>'
            for number, (dx, dy, r, _) in enumerate(STEAM, start=1)
        ),
        "</g>",
    ]
    return css, svg
