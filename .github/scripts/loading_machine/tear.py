# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# .github/scripts/loading_machine/tear.py

"""The oil tear from Godot's right eye onto gear 1 (#1385)."""

from __future__ import annotations

from .style import BG, BLACK, PERIOD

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
        f"{tear_stop(TEAR_FALL)} {{ {hung(dx, dy - TEAR_TIP, 0.9, 1.3)}"
        f" animation-timing-function: {EASE_IN}; }} "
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
            (
                f"@keyframes tear-splash-{number} {{ 0%, {tear_stop(TEAR_HIT)} {{"
                f" transform: translate(0px, 0px); opacity: 0; }} {tear_stop(burst)} {{"
                " transform: translate(0px, 0px); opacity: 1;"
                f" animation-timing-function: {EASE_OUT}; }}"
                f" {tear_stop(TEAR_HIT + SPLASH_TIME)}, 100% {{ transform:"
                f" translate({fx:g}px, {fy:g}px); opacity: 0; }} }}"
            ),
            f".tear-splash.s{number} {{ animation-name: tear-splash-{number}; }}",
        ]

    outline = f'stroke="{BG}" stroke-width="{TEAR_OUTLINE:g}"'
    sx, sy, srx, sry = TEAR_SHINE
    svg = [
        '<g class="oil-tear">',
        *(
            f'  <circle class="tear-splash s{number} anim tear" cx="{lx:g}" cy="{ly:g}"'
            f' r="{r:g}" fill="{BLACK}" {outline}/>'
            for number, (_, _, r) in enumerate(SPLASH, start=1)
        ),
        (
            f'  <g class="tear-drop anim tear"><path d="{TEAR_DROP}" fill="{BLACK}"'
            f' {outline} stroke-linejoin="round"/><ellipse cx="{sx:g}" cy="{sy:g}"'
            f' rx="{srx:g}" ry="{sry:g}" fill="{BG}"/></g>'
        ),
        "</g>",
    ]
    return css, svg
