# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# .github/scripts/loading_machine/railway_timing.py

"""
Where the carts and tunnels stand, and when the carts roll and the shutters move
(#1390).

Two carts take turns, each on a CART_PERIOD loop, CART_TURN apart. The shutters
are timed from the carts' rolls, and a cart goes back from the right tunnel to
the left one only while both shutters are down (``cart_jump()``).
``check_carts()`` stops the generator if the timing breaks #1390's rules.
``railway.py`` draws all this and writes its keyframes.
"""

from __future__ import annotations

import math

from .conveyor import BELT_MID_R, BELT_T, X_RIGHT

# ---------------------------------------------------------------- layout and timeline

ARCH_X = (850.0, 2050.0)
"""
Centres of the left and right tunnels' arches. The left one stands between
the gears and the conveyor's left leg, the right one near the ``viewBox``'s
right edge, so the carts pass under the whole conveyor.
"""


OPENING = 90.0
"""Half the width of an arch's opening; a cart (CART_HALF) fits inside it."""


RING = 26.0
"""Thickness of an arch's ring and piers."""


CART_HALF = 70.0
"""Half a cart's width; it fits inside an arch's opening (OPENING)."""


CART_STOP_X = X_RIGHT + BELT_MID_R + BELT_T / 2
"""
Where a cart stops: its centre under the conveyor's end, the outer edge of the
belt round the right roller, where a crate tips off (#1392).
"""


CART_PERIOD = 4.0
"""Seconds per cart loop. It divides 12 s, so the scene still loops every 12 s."""


CARTS = 2
"""Carts taking turns. One stops under the conveyor's end every CART_TURN seconds."""


CART_TURN = CART_PERIOD / CARTS
"""Seconds between two carts' stops (2 s), and the shutters' cycle."""


CART_LEAVE, CART_IN, CART_OUT = 0.8, 1.5, 2.2
"""
One cart's timeline, in seconds into its loop. It stands under the conveyor's
end from 0 until CART_LEAVE, as long as a crate needs to tip in (#1392); rolls
right into the right tunnel, at rest inside it by CART_IN; goes back to the
left tunnel unseen (``cart_jump()``); rolls out of the left tunnel from
CART_OUT and brakes to a stop under the conveyor's end at CART_PERIOD.
"""


SHUTTER_ROLL = 0.25
"""Seconds a shutter takes to roll up or down."""


SHUTTER_MARGIN = 0.05
"""
Seconds a shutter is fully open before a cart reaches its arch, and stays open after it.
"""


def ease(u: float) -> float:
    """
    Share of a roll covered at a share of its time: from rest to rest.

    Args:
        u: Share of the roll's time, 0 to 1.

    Returns:
        float: Share of the distance, 0 to 1. Speed is zero at both ends.
    """
    return (1 - math.cos(math.pi * u)) / 2


def roll(t: float, start: float, end: float, x0: float, x1: float) -> float:
    """
    A cart's centre x during one roll, from rest at x0 to rest at x1.

    Args:
        t: Seconds into the loop, between start and end.
        start: When the roll starts.
        end: When it ends.
        x0: Where it starts.
        x1: Where it ends.

    Returns:
        float: The centre x.
    """
    return x0 + (x1 - x0) * ease((t - start) / (end - start))


def leaving() -> tuple[float, float, float, float]:
    """
    The roll from under the conveyor's end into the right tunnel: start, end, x0, x1.
    """
    return CART_LEAVE, CART_IN, CART_STOP_X, ARCH_X[1]


def coming() -> tuple[float, float, float, float]:
    """
    The roll out of the left tunnel to under the conveyor's end: start, end, x0, x1.
    """
    return CART_OUT, CART_PERIOD, ARCH_X[0], CART_STOP_X


def rolling(t: float) -> float | None:
    """
    A cart's centre x while it is in view or rolls, or None while it is hidden.

    Args:
        t: Seconds into the cart's loop (any number; taken modulo CART_PERIOD).

    Returns:
        float | None: The centre x, or None between CART_IN and CART_OUT, when
        the cart is in a tunnel and goes back (``cart_x()`` places it then).
    """
    t %= CART_PERIOD
    if t <= CART_LEAVE:
        return CART_STOP_X
    if t <= CART_IN:
        return roll(t, *leaving())
    if t < CART_OUT:
        return None
    return roll(t, *coming())


def passing(x: float, start: float, end: float, x0: float, x1: float) -> float:
    """
    When a cart's centre passes x during one roll (it only moves one way).

    Args:
        x: The centre x to find; outside the roll, its start or end time.
        start: When the roll starts.
        end: When it ends.
        x0: Where it starts.
        x1: Where it ends.

    Returns:
        float: Seconds into the loop.
    """
    low, high = start, end
    for _ in range(60):
        middle = (low + high) / 2
        if (roll(middle, start, end, x0, x1) < x) == (x1 > x0):
            low = middle
        else:
            high = middle
    return (low + high) / 2


def shutter_times() -> dict[str, tuple[float, float, float, float]]:
    """
    When each shutter starts and ends rolling up, and starts and ends rolling down.

    Times are in seconds into cart 1's loop; the other cart's are CART_TURN
    later. The left shutter is up before the cart starts rolling out of the
    left tunnel and goes down once the cart is past its arch. The right one is
    up before the cart reaches its arch and goes down once the cart is inside
    its opening.

    Returns:
        dict[str, tuple[float, float, float, float]]: Up-start, up, down-start
        and down, for ``left`` and ``right``.
    """
    left_open = CART_OUT
    left_close = (
        passing(ARCH_X[0] + OPENING + RING + CART_HALF, *coming()) + SHUTTER_MARGIN
    )
    right_open = (
        passing(ARCH_X[1] - OPENING - RING - CART_HALF, *leaving()) - SHUTTER_MARGIN
    )
    right_close = passing(ARCH_X[1] - OPENING + CART_HALF, *leaving()) + SHUTTER_MARGIN
    return {
        "left": (
            left_open - SHUTTER_ROLL,
            left_open,
            left_close,
            left_close + SHUTTER_ROLL,
        ),
        "right": (
            right_open - SHUTTER_ROLL,
            right_open,
            right_close,
            right_close + SHUTTER_ROLL,
        ),
    }


def shutter_open(side: str, t: float) -> float:
    """
    How far a shutter is rolled up at a time: 0 down, 1 up.

    Args:
        side: ``left`` or ``right``.
        t: Seconds into cart 1's loop (any number).

    Returns:
        float: 0 to 1, from every cart's pass.
    """
    up_start, up, down_start, down = shutter_times()[side]
    t %= CART_TURN
    shares = []
    # A pass's times reach from before cart 1's loop starts to past its first
    # turn, so look a few turns either side for the passes covering t.
    for shift in range(-2, 3):
        s = t + shift * CART_TURN
        if up_start <= s <= up:
            shares.append((s - up_start) / SHUTTER_ROLL)
        elif up < s < down_start:
            shares.append(1.0)
        elif down_start <= s <= down:
            shares.append((down - s) / SHUTTER_ROLL)
    return max(shares, default=0.0)


def cart_jump() -> float:
    """
    When a cart goes back from the right tunnel to the left one.

    The middle of the longest time, after it is at rest in the right tunnel and
    before the left shutter starts rolling up for it, when both shutters are
    down for every cart.

    Returns:
        float: Seconds into the cart's loop.

    Raises:
        ValueError: Both shutters are never down together for 0.1 s in that time.
    """
    times = shutter_times()
    start, end = CART_IN, times["left"][0]
    # Every time either shutter is not down, for every cart's pass, in order.
    up = sorted(
        (up_start + n * CART_TURN, down + n * CART_TURN)
        for up_start, _, _, down in times.values()
        for n in range(-3, 4)
    )
    gaps, here = [], start
    for opens, closes in up:
        if opens >= end:
            break
        if opens > here:
            gaps.append((here, opens))
        here = max(here, closes)
    if here < end:
        gaps.append((here, end))
    longest = max(gaps, key=lambda gap: gap[1] - gap[0], default=(0.0, 0.0))
    if longest[1] - longest[0] < 0.1:
        raise ValueError("no time when both shutters are down to send a cart back")
    return round((longest[0] + longest[1]) / 2, 3)


def cart_x(t: float) -> float:
    """
    A cart's centre x at any time, hidden or not.

    Args:
        t: Seconds into the cart's loop (any number).

    Returns:
        float: Centre x: in the right tunnel from CART_IN until ``cart_jump()``,
        then in the left one until CART_OUT.
    """
    x = rolling(t)
    if x is not None:
        return x
    return ARCH_X[1] if t % CART_PERIOD < cart_jump() else ARCH_X[0]


def check_carts() -> None:
    """
    Stop if the carts' timing breaks a rule of #1390.

    Checked every 10 ms over a loop: the carts never overlap and a cart is
    never outside the rails between the arches' middles. Then: only one cart
    waits in the left tunnel at a time. (The shutters are timed from the rolls
    in ``shutter_times()``, and ``cart_jump()`` checks they are both down.)

    Raises:
        ValueError: A rule is broken.
    """
    jump = cart_jump()
    for k in range(int(CART_PERIOD * 100)):
        t = k / 100
        xs = sorted(cart_x(t + n * CART_TURN) for n in range(CARTS))
        if any(b - a < 2 * CART_HALF for a, b in zip(xs, xs[1:])):
            raise ValueError(f"carts overlap at {t} s")
        if not (ARCH_X[0] <= xs[0] and xs[-1] <= ARCH_X[1]):
            raise ValueError(f"a cart leaves the rails at {t} s")
    if CART_OUT - jump >= CART_TURN:
        raise ValueError("two carts would wait in the left tunnel")
