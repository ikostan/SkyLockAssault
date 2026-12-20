# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# .github/scripts/loading_machine/railway.py

"""
The carts, rails, tunnels and roll-up shutters, drawn and animated (#1390).

Where they stand and when they move is in ``railway_timing.py``; this module
draws them and writes their keyframes from it.
"""

from __future__ import annotations

import math
from collections.abc import Callable

from . import railway_timing as timing
from .style import BG, BLACK, GROUND

# ---------------------------------------------------------------- drawing

RAIL_TOP = GROUND - 14
"""Top of the rails, level with the conveyor's base: the carts' wheels roll on it."""


RAIL_H = 6.0
"""Rail height; sleepers fill the gap below it, down to the ground."""


SPRING_Y = GROUND - 110
"""Where an arch's round top starts; the shutter hangs from here to the ground."""


DRUM = 16.0
"""Height of a shutter's roll drum, just under the round top of the arch."""


CART_H = 66.0
"""
A cart's height, rim to rails. An empty cart's rim passes 13 units under the
conveyor's belt.
"""


WHEEL_R, WHEEL_X = 14.0, 40.0
"""A cart's wheel radius and how far each wheel is from the cart's centre."""


MOTION_STEP = 0.05
"""Seconds between computed keyframes while a cart rolls."""


def cart_stop(seconds: float) -> str:
    """
    A keyframe selector for a time in a cart's loop.

    Args:
        seconds: Seconds into the loop.

    Returns:
        str: The stop, e.g. ``55.000%``.
    """
    return f"{100 * seconds / timing.CART_PERIOD:.3f}%"


def cart_keyframes(name: str, value_at: Callable[[float], str]) -> str:
    """
    One ``@keyframes`` rule for a cart's loop: held while it stands, computed while it
    rolls.

    Stops sit every MOTION_STEP while it rolls and at each end of a hold. The
    stop at ``cart_jump()`` holds the right tunnel's value and steps straight
    to the next stop's, the left tunnel's at CART_OUT, so the cart goes back
    with nothing drawn on the way.

    Args:
        name: Animation name.
        value_at: Declarations for a time in seconds.

    Returns:
        str: The rule, on one line.
    """

    def run(start: float, end: float) -> list[str]:
        steps = max(1, round((end - start) / MOTION_STEP))
        return [
            f"{cart_stop(t)} {{ {value_at(t)} }}"
            for t in (start + (end - start) * k / steps for k in range(steps + 1))
        ]

    jump = (
        f"{cart_stop(timing.cart_jump())} {{ {value_at(timing.CART_IN)} "
        "animation-timing-function: steps(1, start); }"
    )
    stops = [
        f"0.000% {{ {value_at(0)} }}",
        *run(timing.CART_LEAVE, timing.CART_IN),
        jump,
        *run(timing.CART_OUT, timing.CART_PERIOD),
    ]
    return f"@keyframes {name} {{ {' '.join(stops)} }}"


def shutter_keyframes(side: str) -> str:
    """
    One ``@keyframes`` rule for a shutter: it slides up into its drum and back down.

    It runs on CART_TURN, as each cart's pass rolls it up once.

    Args:
        side: ``left`` or ``right``.

    Returns:
        str: The rule, on one line.
    """
    times = sorted(
        {0.0, timing.CART_TURN}
        | {t % timing.CART_TURN for t in timing.shutter_times()[side]}
    )
    lift = GROUND - SPRING_Y
    stops = " ".join(
        f"{100 * t / timing.CART_TURN:.3f}% {{ transform: translate(0px, "
        # "or 0.0": a shutter that is down is written 0.00px, not -0.00px.
        f"{-lift * timing.shutter_open(side, t) or 0.0:.2f}px); }}"
        for t in times
    )
    return f"@keyframes shutter-{side} {{ {stops} }}"


def arch(cx: float) -> list[str]:
    """
    A tunnel's arch: a black ring on two piers, a keystone and grey joints.

    Args:
        cx: The arch's centre x.

    Returns:
        list[str]: SVG lines.
    """
    outer = timing.OPENING + timing.RING
    ring = (
        f"M{cx - outer:g} {GROUND:g} V{SPRING_Y:g} A{outer:g} {outer:g} 0 0 1"
        f" {cx + outer:g} {SPRING_Y:g} V{GROUND:g} H{cx + timing.OPENING:g}"
        f" V{SPRING_Y:g} A{timing.OPENING:g} {timing.OPENING:g} 0 0 0"
        f" {cx - timing.OPENING:g} {SPRING_Y:g} V{GROUND:g} Z"
    )
    intrados = (
        f"M{cx - timing.OPENING:g} {GROUND:g} V{SPRING_Y:g} A{timing.OPENING:g}"
        f" {timing.OPENING:g} 0 0 1 {cx + timing.OPENING:g} {SPRING_Y:g} V{GROUND:g}"
    )

    def polar(r: float, degrees: float) -> str:
        a = math.radians(degrees)
        return f"{cx + r * math.cos(a):.2f} {SPRING_Y - r * math.sin(a):.2f}"

    # Seven stones round the ring; the keystone replaces the middle one's joints.
    joints = " ".join(
        f"M{polar(timing.OPENING, a)} L{polar(outer, a)}"
        for a in (180 / 7, 360 / 7, 900 / 7, 1080 / 7)
    )
    piers = " ".join(
        f"M{x0:g} {y:g} H{x0 + timing.RING:g}"
        for x0 in (cx - outer, cx + timing.OPENING)
        for y in (SPRING_Y, (SPRING_Y + GROUND) / 2)
    )
    keystone = (
        f"M{polar(timing.OPENING - 4, 80)} L{polar(outer + 14, 78)} "
        f"L{polar(outer + 14, 102)} L{polar(timing.OPENING - 4, 100)} Z"
    )
    return [
        f'<path d="{ring}" fill="{BLACK}"/>',
        (
            f'<path d="{intrados} {joints} {piers}" fill="none" stroke="{BG}"'
            ' stroke-width="3"/>'
        ),
        (
            f'<path d="{keystone}" fill="{BLACK}" stroke="{BG}" stroke-width="3"'
            ' stroke-linejoin="round"/>'
        ),
    ]


def shutter(side: str, cx: float) -> list[str]:
    """
    A roll-up shutter in an arch's opening, under its drum.

    The slatted panel hangs from SPRING_Y to the ground and slides up into the
    drum; a clip path keeps it inside the opening, so it vanishes into the drum.

    Args:
        side: ``left`` or ``right``.
        cx: The arch's centre x.

    Returns:
        list[str]: SVG lines.
    """
    slats = "".join(
        f'<rect x="{cx - timing.OPENING:g}" y="{y:g}" width="{2 * timing.OPENING:g}"'
        f' height="3" fill="{BG}"/>'
        for y in range(round(SPRING_Y) + 10, round(GROUND) - 12, 12)
    )
    return [
        f'<g clip-path="url(#shutter-clip-{side})">',
        (
            f'  <g class="shutter {side} anim shutters"><rect'
            f' x="{cx - timing.OPENING:g}" y="{SPRING_Y:g}"'
            f' width="{2 * timing.OPENING:g}" height="{GROUND - SPRING_Y:g}"'
            f' fill="{BLACK}"/>{slats}<rect x="{cx - timing.OPENING:g}"'
            f' y="{GROUND - 9:g}" width="{2 * timing.OPENING:g}" height="5"'
            f' fill="{BG}"/></g>'
        ),
        "</g>",
        (
            f'<rect x="{cx - timing.OPENING + 4:g}" y="{SPRING_Y - DRUM:g}"'
            f' width="{2 * timing.OPENING - 8:g}" height="{DRUM:g}" rx="{DRUM / 2:g}"'
            f' fill="{BLACK}" stroke="{BG}" stroke-width="3"/>'
        ),
    ]


def cart(number: int, cargo: str = "") -> str:
    """
    One cart, drawn round the middle of its wheels' contact line.

    Args:
        number: 1 or 2; cart 2 runs CART_TURN behind cart 1.
        cargo: SVG drawn in the cart before its body, so the body hides its
            lower part: the crate it carries (#1392).

    Returns:
        str: One ``<g>`` element.
    """
    body = (
        f"M{-timing.CART_HALF + 4:g} {-CART_H + 6:g} H{timing.CART_HALF - 4:g} "
        f"L{timing.CART_HALF - 16:g} -24 H{-timing.CART_HALF + 16:g} Z"
    )

    def wheel(x: float) -> str:
        return (
            f'<g transform="translate({x:g} {-WHEEL_R:g})"><g class="cart-wheel anim'
            f' carts"><circle r="{WHEEL_R:g}" fill="{BLACK}"/><circle'
            f' r="{WHEEL_R * 0.55:g}" fill="{BG}"/><circle r="{WHEEL_R * 0.25:g}"'
            f' fill="{BLACK}"/><rect x="-1.5" y="{-WHEEL_R * 0.55:g}" width="3"'
            f' height="{WHEEL_R * 0.3:g}" fill="{BLACK}"/></g></g>'
        )

    rivets = "".join(
        f'<circle cx="{x:g}" cy="-36" r="3" fill="{BG}"/>' for x in (-36, 0, 36)
    )
    return (
        f'<g class="cart c{number} anim carts">{cargo}<path d="{body}"'
        f' fill="{BLACK}"/><rect'
        f' x="{-timing.CART_HALF:g}" y="{-CART_H:g}" width="{2 * timing.CART_HALF:g}"'
        f' height="9" rx="3" fill="{BLACK}"/><rect x="{-timing.CART_HALF + 12:g}"'
        f' y="-52" width="{2 * timing.CART_HALF - 24:g}" height="3"'
        f' fill="{BG}"/>{rivets}{wheel(-WHEEL_X)}{wheel(WHEEL_X)}</g>'
    )


def railway(cargo: str = "") -> tuple[list[str], list[str], list[str], list[str]]:
    """
    The rails, the two tunnels, their shutters and the two carts (#1390).

    The carts take turns: each one's loop is CART_PERIOD, and cart 2 runs
    CART_TURN behind cart 1, so one stops under the conveyor's end every
    CART_TURN. The shutters run on CART_TURN, each rolled up once per pass.

    Args:
        cargo: SVG drawn in each cart, behind its body (#1392).

    Returns:
        tuple[list[str], list[str], list[str], list[str]]: CSS rules; SVG drawn
        under the carts (the tunnels' dark insides, the rails); the carts; and
        SVG drawn over them (shutters, drums and arches).
    """
    timing.check_carts()

    def wheel_turn(t: float) -> float:
        # Rolling right turns the wheels clockwise on screen: a rising angle.
        return math.degrees((timing.cart_x(t) - timing.CART_STOP_X) / WHEEL_R)

    css = [
        cart_keyframes(
            "cart-run",
            lambda t: (
                f"transform: translate({timing.cart_x(t):.2f}px, {RAIL_TOP:g}px);"
            ),
        ),
        cart_keyframes(
            "cart-wheel", lambda t: f"transform: rotate({wheel_turn(t):.2f}deg);"
        ),
        shutter_keyframes("left"),
        shutter_keyframes("right"),
        f".machine .anim.carts {{ animation-duration: {timing.CART_PERIOD:g}s; }}",
        f".machine .anim.shutters {{ animation-duration: {timing.CART_TURN:g}s; }}",
        ".cart { animation-name: cart-run; }",
        ".cart-wheel { animation-name: cart-wheel; }",
        *(
            f".cart.c{n}, .cart.c{n} .cart-wheel {{ animation-delay:"
            f" {-(n - 1) * timing.CART_TURN:g}s; }}"
            for n in range(2, timing.CARTS + 1)
        ),
        ".shutter.left { animation-name: shutter-left; }",
        ".shutter.right { animation-name: shutter-right; }",
    ]
    rail_x0, rail_x1 = (
        timing.ARCH_X[0] - timing.OPENING - timing.RING,
        timing.ARCH_X[1] + timing.OPENING + timing.RING,
    )
    sleepers = " ".join(
        f"M{x:g} {RAIL_TOP + RAIL_H:g} h14 V{GROUND:g} h-14 Z"
        for x in range(round(rail_x0) + 8, round(rail_x1) - 14, 36)
    )
    under = [
        '<g class="railway">',
        "  <defs>",
        *(
            f'    <clipPath id="shutter-clip-{side}"><rect x="{cx - timing.OPENING:g}"'
            f' y="{SPRING_Y:g}" width="{2 * timing.OPENING:g}"'
            f' height="{GROUND - SPRING_Y:g}"/></clipPath>'
            for side, cx in zip(("left", "right"), timing.ARCH_X)
        ),
        "  </defs>",
        *(
            f'  <path class="tunnel-inside" d="M{cx - timing.OPENING:g} {GROUND:g}'
            f" V{SPRING_Y:g} A{timing.OPENING:g} {timing.OPENING:g} 0 0 1"
            f' {cx + timing.OPENING:g} {SPRING_Y:g} V{GROUND:g} Z" fill="{BLACK}"/>'
            for cx in timing.ARCH_X
        ),
        (
            f'  <rect class="rail" x="{rail_x0:g}" y="{RAIL_TOP:g}"'
            f' width="{rail_x1 - rail_x0:g}" height="{RAIL_H:g}" fill="{BLACK}"/>'
        ),
        f'  <path d="{sleepers}" fill="{BLACK}"/>',
        "</g>",
    ]
    carts = [
        '<g class="carts">',
        *(f"  {cart(n, cargo)}" for n in range(1, timing.CARTS + 1)),
        "</g>",
    ]
    over = [
        '<g class="tunnels">',
        *(
            f"  {line}"
            for side, cx in zip(("left", "right"), timing.ARCH_X)
            for line in (*shutter(side, cx), *arch(cx))
        ),
        "</g>",
    ]
    return css, under, carts, over
