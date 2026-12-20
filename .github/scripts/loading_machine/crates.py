# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# .github/scripts/loading_machine/crates.py

"""
The hopper over the conveyor's start, its gate and the crates it drops (#1392).

Every CRATE_TURN (2 s) the gate under the hopper swings open and a crate falls
onto the belt, rides it to the right roller, rolls over it and drops into the
cart standing under the conveyor's end (#1390); the cart takes it into the
right tunnel. Each crate's run, from the hopper to a cart, is one gear turn
(CRATE_CYCLE, 6 s), so three crates are on their way at once.

The belt's speed and gear 5's place fix how long a crate rides, so the run
starts with the crate waiting in the hopper, out of sight, for whatever is left
of the 6 s (``run_times()``). A crate never jumps in view: when it lands in a
cart, a crate drawn in that cart (``cart_crate()``) shows from that moment, and
the falling one stays over it for HANDOVER, then goes back into the hopper,
hidden behind its front.
``check_crates()`` stops the generator if the timing or the layout breaks these
rules.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from . import railway_timing as carts
from .conveyor import BELT_MID_R, BELT_SPEED, BELT_T, BELT_TOP, ROLLER_Y, X_RIGHT
from .railway import CART_H, RAIL_TOP, SPRING_Y
from .style import BG, BLACK, G5, GROUND, PERIOD

Point = tuple[float, float]

# ---------------------------------------------------------------- layout

CRATE_HALF = 24.0
"""Half a crate's side. The crate is square and looks the same turned by 90 degrees."""


HOPPER_X = 1290.0
"""The outlet's centre x: where a crate drops onto the belt, clear right of gear 5."""


OUTLET_HALF = 32.0
"""Half the outlet's width; a crate (CRATE_HALF) drops through it."""


DROP = 110.0
"""Height of the gate above the belt's top face: how far a crate falls onto the belt."""


GATE_Y = BELT_TOP - DROP
"""The gate's top face: a waiting crate stands on it, hidden in the hopper."""


GATE_T = 6.0
"""The gate's thickness, under GATE_Y."""


HINGE = (HOPPER_X - OUTLET_HALF, GATE_Y)
"""The gate's hinge, at the outlet's left edge; it swings down clockwise to open."""


FUNNEL_H, BIN_H, BIN_HALF = 70.0, 100.0, 85.0
"""The funnel's height, the bin's height above it and half the bin's width."""


POST_X = HOPPER_X + 130.0
"""The post holding the hopper, right of it; it stands on the conveyor's base."""


R_OUT = BELT_MID_R + BELT_T / 2
"""Radius of the belt's outer face round the right roller."""


RIM_Y = RAIL_TOP - CART_H
"""A cart's rim, while the cart is on the rails."""


CRATE_STICK = 22.0
"""How far a crate in a cart sticks out over the rim."""


LAND_Y = RIM_Y - CRATE_STICK + CRATE_HALF
"""A crate's centre y in a cart."""


LAND_X = X_RIGHT + R_OUT + CRATE_HALF
"""
A crate's centre x as it drops off the belt and lands in a cart: it has rolled a
quarter turn round the right roller and leans on the belt's outer face.
"""


# ---------------------------------------------------------------- clock

GRAVITY = 1600.0
"""Units/s^2 a crate speeds up by as it falls, from the gate and off the belt."""


GATE_SWING = 0.2
"""Seconds the gate takes to swing open or shut."""


CRATE_CYCLE = PERIOD
"""Seconds per crate's run, hopper to cart: one gear turn (6 s)."""


CRATES = 3
"""Crates on their way at once: one leaves the hopper every CRATE_TURN."""


if CRATES <= 0 or CRATE_CYCLE <= 0:
    raise ValueError("CRATES and CRATE_CYCLE must be positive")

CRATE_TURN = CRATE_CYCLE / CRATES
"""Seconds between two crates (2 s): one per cart (``railway_timing.CART_TURN``)."""


CRATE_LAND = 0.3
"""
When a crate lands in a cart, in seconds into the cart's loop: the cart stands under
the conveyor's end from 0 until ``CART_LEAVE`` (0.8 s).
"""


HANDOVER = 0.05
"""
Seconds a landed crate stays in the cart, over the crate drawn there, before it goes
back into the hopper: the two overlap, so no frame shows neither.
"""


FALL_STEP = 0.025
"""Seconds between computed keyframes while a crate falls or rolls."""


CLEARANCE = 2.0
"""Least gap, in units, between a crate and the gate, gear 5 or the belt."""


# ---------------------------------------------------------------- motion


def spin() -> float:
    """A crate's turn speed round the right roller (rad/s): it turns with the belt."""
    return BELT_SPEED / R_OUT


def on_roller(angle: float) -> Point:
    """
    A crate's centre when it has turned by ``angle`` round the right roller.

    Args:
        angle: Radians, clockwise on screen, from where the belt starts to curve.

    Returns:
        Point: The centre; its bottom face touches the belt's outer face.
    """
    radius = R_OUT + CRATE_HALF
    return X_RIGHT + radius * math.sin(angle), ROLLER_Y - radius * math.cos(angle)


def drop_off() -> tuple[float, float]:
    """
    A crate leaving the belt: its speed then (units/s, straight down) and fall time.

    The belt is slow, so the crate doesn't fly off: it rolls round the right
    roller with the belt until it stands on its side, leaning on the belt's
    outer face, and drops from there into the cart below, landing at LAND_X.

    Returns:
        tuple[float, float]: Speed, and seconds until its centre is at LAND_Y.
    """
    speed = (R_OUT + CRATE_HALF) * spin()
    height = LAND_Y - ROLLER_Y
    return speed, (-speed + math.sqrt(speed**2 + 2 * GRAVITY * height)) / GRAVITY


def run_times() -> dict[str, float]:
    """
    One crate's run, in seconds from when it lands in a cart.

    It stays there over the cart's own crate until ``back``, then waits in the
    hopper on the gate until ``wait``, the gate swings open (``open``), it falls
    onto the belt (``belt``), rides to the right roller (``tip``), rolls a
    quarter turn round it (``drop``) and falls into a cart (``cart``,
    CRATE_CYCLE). The ride is set by the belt's speed and the hopper's place, so
    whatever is left of the cycle is spent waiting in the hopper.

    Returns:
        dict[str, float]: Those times, in order.

    Raises:
        ValueError: The run takes longer than CRATE_CYCLE, leaving no time to
            wait in the hopper.
    """
    drop = math.sqrt(2 * DROP / GRAVITY)
    ride = (X_RIGHT - HOPPER_X) / BELT_SPEED
    roll = math.pi / 2 / spin()
    fall = drop_off()[1]
    wait = CRATE_CYCLE - (HANDOVER + GATE_SWING + drop + ride + roll + fall)
    if wait < 0.1:
        raise ValueError(
            f"a crate's run needs {CRATE_CYCLE - wait:.2f} s, more than the"
            f" {CRATE_CYCLE:g} s cycle"
        )
    times = {"back": HANDOVER, "wait": HANDOVER + wait}
    times["open"] = times["wait"] + GATE_SWING
    times["belt"] = times["open"] + drop
    times["tip"] = times["belt"] + ride
    times["drop"] = times["tip"] + roll
    times["cart"] = CRATE_CYCLE
    return times


def crate_at(
    s: float, times: dict[str, float] | None = None
) -> tuple[float, float, float]:
    """
    A crate's centre and how far it has turned, at a time in its run.

    Args:
        s: Seconds into the run, 0 to CRATE_CYCLE.
        times: ``run_times()``, when the caller already has them.

    Returns:
        tuple[float, float, float]: Centre x, centre y and degrees turned
        clockwise on screen.
    """
    times = run_times() if times is None else times
    rest = GATE_Y - CRATE_HALF
    if s < times["back"]:
        return crate_at(times["cart"], times)
    if s <= times["open"]:
        return HOPPER_X, rest, 0.0
    if s <= times["belt"]:
        return HOPPER_X, rest + GRAVITY * (s - times["open"]) ** 2 / 2, 0.0
    if s <= times["tip"]:
        return HOPPER_X + BELT_SPEED * (s - times["belt"]), BELT_TOP - CRATE_HALF, 0.0
    if s <= times["drop"]:
        angle = spin() * (s - times["tip"])
        return (*on_roller(angle), math.degrees(angle))
    speed, _ = drop_off()
    tau = min(s, times["cart"]) - times["drop"]
    return LAND_X, ROLLER_Y + speed * tau + GRAVITY * tau**2 / 2, 90.0


def crate_page(
    t: float, number: int = 1, times: dict[str, float] | None = None
) -> tuple[float, float, float]:
    """
    A crate's centre and turn at a time on the page's clock.

    Crate 1 lands in cart 1 at CRATE_LAND; crate n leaves the hopper
    (n - 1) x CRATE_TURN after crate 1.

    Args:
        t: Seconds on the page's clock (any number).
        number: 1 to CRATES.
        times: ``run_times()``, when the caller already has them.

    Returns:
        tuple[float, float, float]: As ``crate_at()``. At the landing itself,
        the landed crate (it goes back into the hopper right after).
    """
    s = (t - CRATE_LAND - (number - 1) * CRATE_TURN) % CRATE_CYCLE
    return crate_at(s if s > 0 else CRATE_CYCLE, times)


def gate_clear() -> float:
    """
    When the crate that just dropped is out of the gate's reach, in seconds of its run.

    The gate swings shut only then, so it never sweeps through the crate.

    Returns:
        float: Seconds into the crate's run.

    Raises:
        ValueError: The crate is still in the gate's reach as it leaves the belt.
    """
    times = run_times()
    reach = 2 * OUTLET_HALF + GATE_T + CLEARANCE
    steps = round((times["tip"] - times["belt"]) / 0.01)
    for k in range(steps + 1):
        s = times["belt"] + k * 0.01
        if distance_to_polygon(HINGE, crate_corners(*crate_at(s, times))) > reach:
            return round(s, 3)
    raise ValueError("a crate never leaves the gate's reach")


def gate_angle(t: float, clear: float | None = None) -> float:
    """
    How far the gate has swung open at a time on the page's clock.

    Args:
        t: Seconds on the page's clock (any number).
        clear: ``gate_clear()``, when the caller already has it.

    Returns:
        float: Degrees clockwise on screen: 0 shut, 90 open (hanging down).
    """
    times = run_times()
    shut = (gate_clear() if clear is None else clear) - times["wait"]
    u = (t - CRATE_LAND - times["wait"]) % CRATE_TURN
    if u <= GATE_SWING:
        return 90 * carts.ease(u / GATE_SWING)
    if u <= shut:
        return 90.0
    if u <= shut + GATE_SWING:
        return 90 * (1 - carts.ease((u - shut) / GATE_SWING))
    return 0.0


# ---------------------------------------------------------------- shapes and checks


def crate_corners(x: float, y: float, degrees: float) -> list[Point]:
    """
    A crate's corners.

    Args:
        x: Centre x.
        y: Centre y.
        degrees: Turned clockwise on screen.

    Returns:
        list[Point]: Four corners, in order round the square.
    """
    a = math.radians(degrees)
    c, s = math.cos(a), math.sin(a)
    h = CRATE_HALF
    return [
        (x + dx * c - dy * s, y + dx * s + dy * c)
        for dx, dy in ((-h, -h), (h, -h), (h, h), (-h, h))
    ]


def gate_corners(degrees: float) -> list[Point]:
    """
    The gate's corners when it has swung open by ``degrees``.

    Args:
        degrees: 0 shut, 90 open.

    Returns:
        list[Point]: Four corners, in order round the flap.
    """
    a = math.radians(degrees)
    c, s = math.cos(a), math.sin(a)
    hx, hy = HINGE
    return [
        (hx + dx * c - dy * s, hy + dx * s + dy * c)
        for dx, dy in (
            (0, 0),
            (2 * OUTLET_HALF, 0),
            (2 * OUTLET_HALF, GATE_T),
            (0, GATE_T),
        )
    ]


def overlap(a: Sequence[Point], b: Sequence[Point]) -> float:
    """
    How deep two convex polygons overlap (separating axis test).

    Args:
        a: One polygon's corners, in order.
        b: The other's.

    Returns:
        float: 0 when they are apart or only touch; else the least depth.
    """
    depth = math.inf
    for poly in (a, b):
        for (x0, y0), (x1, y1) in zip(poly, [*poly[1:], poly[0]]):
            nx, ny = y0 - y1, x1 - x0
            norm = math.hypot(nx, ny)
            on_a = [(px * nx + py * ny) / norm for px, py in a]
            on_b = [(px * nx + py * ny) / norm for px, py in b]
            depth = min(depth, min(max(on_a), max(on_b)) - max(min(on_a), min(on_b)))
            if depth <= 0:
                return 0.0
    return depth


def distance_to_polygon(point: Point, poly: Sequence[Point]) -> float:
    """
    Distance from a point to a convex polygon: 0 inside it.

    Args:
        point: The point.
        poly: The polygon's corners, in order.

    Returns:
        float: The distance.
    """
    px, py = point
    edges = list(zip(poly, [*poly[1:], poly[0]]))
    crossings = [
        (x1 - x0) * (py - y0) - (y1 - y0) * (px - x0) for (x0, y0), (x1, y1) in edges
    ]
    if all(c >= 0 for c in crossings) or all(c <= 0 for c in crossings):
        return 0.0

    def to_edge(p0: Point, p1: Point) -> float:
        (x0, y0), (x1, y1) = p0, p1
        length = (x1 - x0) ** 2 + (y1 - y0) ** 2
        u = max(0.0, min(1.0, ((px - x0) * (x1 - x0) + (py - y0) * (y1 - y0)) / length))
        return math.hypot(px - x0 - u * (x1 - x0), py - y0 - u * (y1 - y0))

    return min(to_edge(p0, p1) for p0, p1 in edges)


def rim_time() -> float | None:
    """
    When a falling crate first dips below a cart's rim, in seconds into the cart's loop.

    Returns:
        float | None: Negative if it dips below the rim before the cart has
        stopped; ``None`` if it never dips below the rim.
    """
    times = run_times()
    steps = round((times["cart"] - times["drop"]) / 0.001)
    for k in range(steps + 1):
        s = times["drop"] + k * 0.001
        if max(y for _, y in crate_corners(*crate_at(s, times))) > RIM_Y:
            return s - CRATE_CYCLE + CRATE_LAND
    return None


def check_crates() -> None:
    """
    Stop if the hopper, its gate or the crates break a rule of #1392.

    One crate leaves the hopper per cart, its run divides the 12 s scene, it
    lands in a cart standing under the conveyor's end and fits in it, below the
    shut shutter's top; checked every 5 ms over a run, no crate touches the
    gate, gear 5 or the belt round the right roller.

    Raises:
        ValueError: A rule is broken.
    """
    if not math.isclose(CRATE_TURN, carts.CART_TURN):
        raise ValueError("one crate must leave the hopper per cart")
    if not math.isclose(12 / CRATE_CYCLE, round(12 / CRATE_CYCLE)):
        raise ValueError("the crates' cycle must divide 12 s")
    if not math.isclose(CRATE_CYCLE, PERIOD):
        raise ValueError("the crates' cycle must match the animation period")
    rim = rim_time()
    if not (0 <= (rim or 0) and CRATE_LAND + 0.2 <= carts.CART_LEAVE):
        raise ValueError(
            "a crate must drop into a cart standing under the conveyor's end"
        )
    # In the cart: inside its rim, and below the shut right shutter's top, with
    # room in the tunnel's opening.
    offset = LAND_X - carts.CART_STOP_X
    if (
        abs(offset) + CRATE_HALF > carts.CART_HALF - 4
        or abs(offset) + CRATE_HALF > carts.OPENING
        or LAND_Y - CRATE_HALF < SPRING_Y
    ):
        raise ValueError("a crate doesn't fit in a cart behind a shut shutter")
    if rim is None:
        raise ValueError("a crate must dip below a cart's rim as it falls")
    times, clear = run_times(), gate_clear()
    if clear + GATE_SWING > CRATE_TURN - 0.05:
        raise ValueError("the gate isn't shut before the next crate waits on it")
    for k in range(round(CRATE_CYCLE / 0.005)):
        t = k * 0.005
        gate = gate_corners(gate_angle(t, clear))
        for number in range(1, CRATES + 1):
            box = crate_corners(*crate_page(t, number, times))
            if overlap(gate, box) > 0.01:
                raise ValueError(f"crate {number} runs into the gate at {t:.3f} s")
            if distance_to_polygon(G5[:2], box) < G5[2] + CLEARANCE:
                raise ValueError(f"crate {number} touches gear 5 at {t:.3f} s")
            s = (t - CRATE_LAND - (number - 1) * CRATE_TURN) % CRATE_CYCLE
            if (
                s >= times["tip"]
                and distance_to_polygon((X_RIGHT, ROLLER_Y), box) < R_OUT - 0.01
            ):
                raise ValueError(f"crate {number} cuts into the belt at {t:.3f} s")


# ---------------------------------------------------------------- CSS and SVG


def stop(t: float, period: float) -> str:
    """
    A keyframe selector for a time in a cycle.

    Args:
        t: Seconds into the cycle.
        period: The cycle's length.

    Returns:
        str: The stop, e.g. ``5.000%``.
    """
    return f"{100 * t / period:.3f}%"


def place(x: float, y: float, degrees: float) -> str:
    """One crate's ``transform`` declaration."""
    # "or 0.0": no -0.00deg.
    return (
        f"transform: translate({x:.2f}px, {y:.2f}px) rotate({degrees or 0.0:.2f}deg);"
    )


def crate_keyframes() -> str:
    """
    The crates' ``@keyframes`` rule, crate 1's run on the page's clock.

    Stops sit at each change of motion, and every FALL_STEP while the crate
    falls or rolls; it rides the belt in a straight line at a steady speed, so
    that needs no stops in between. HANDOVER after CRATE_LAND, the landed crate
    steps straight back into the hopper (``steps(1, start)``); the crate drawn
    in the cart shows from CRATE_LAND.

    Returns:
        str: The rule, on one line.
    """
    times = run_times()
    runs = [(times["open"], times["belt"]), (times["tip"], times["cart"])]
    moments = {*times.values(), 0.0}
    for start, end in runs:
        steps = max(1, round((end - start) / FALL_STEP))
        moments |= {start + (end - start) * k / steps for k in range(steps + 1)}
    # Rounded, so a time that wraps to 5.9999... and one at 6 make one stop.
    page = {round((s + CRATE_LAND) % CRATE_CYCLE, 6) for s in moments}
    page |= {0.0, CRATE_CYCLE}
    stops = []
    back = round(CRATE_LAND + times["back"], 6)
    for t in sorted(page):
        if math.isclose(t, back):
            stops.append(
                f"{stop(t, CRATE_CYCLE)} {{ {place(*crate_at(CRATE_CYCLE))} "
                "animation-timing-function: steps(1, start); }"
            )
        else:
            stops.append(f"{stop(t, CRATE_CYCLE)} {{ {place(*crate_page(t))} }}")
    return f"@keyframes crate-run {{ {' '.join(stops)} }}"


def gate_keyframes() -> str:
    """
    The gate's ``@keyframes`` rule, on CRATE_TURN: it swings open once per crate.

    Returns:
        str: The rule, on one line.
    """
    times, clear = run_times(), gate_clear()
    opens = (CRATE_LAND + times["wait"]) % CRATE_TURN
    moments = {0.0, CRATE_TURN}
    for start in (0.0, clear - times["wait"]):
        moments |= {
            round((opens + start + GATE_SWING * k / 8) % CRATE_TURN, 6)
            for k in range(9)
        }
    stops = " ".join(
        f"{stop(t, CRATE_TURN)} {{ transform: rotate("
        f"{gate_angle(t, clear) or 0.0:.2f}deg); }}"
        for t in sorted(moments)
    )
    return f"@keyframes hopper-gate {{ {stops} }}"


def cart_load_keyframes() -> str:
    """
    The crate in a cart: shown from CRATE_LAND until the cart goes back unseen.

    Returns:
        str: The rule, on one line, on a cart's loop (``CART_PERIOD``).
    """
    period = carts.CART_PERIOD
    held = "animation-timing-function: steps(1, end);"
    return (
        f"@keyframes cart-load {{ 0.000% {{ opacity: 0; {held} }} "
        f"{stop(CRATE_LAND, period)} {{ opacity: 1; {held} }} "
        f"{stop(carts.cart_jump(), period)} {{ opacity: 0; }} "
        "100.000% { opacity: 0; } }"
    )


def crate_shape() -> str:
    """A crate drawn round its centre: frame and cross brace, the same turned 90deg."""
    h, inset = CRATE_HALF, CRATE_HALF - 6
    return (
        f'<rect x="{-h:g}" y="{-h:g}" width="{2 * h:g}" height="{2 * h:g}"'
        f' fill="{BLACK}"/><path d="M{-inset:g} {-inset:g} H{inset:g} V{inset:g}'
        f" H{-inset:g} Z M{-inset:g} {-inset:g} L{inset:g} {inset:g} M{inset:g}"
        f' {-inset:g} L{-inset:g} {inset:g}" fill="none" stroke="{BG}"'
        ' stroke-width="3" stroke-linejoin="round"/>'
    )


def cart_crate() -> str:
    """
    The crate a cart carries, for ``railway.cart()``: drawn first, behind the cart.

    Returns:
        str: One ``<g>`` element, round the cart's origin, hidden at first.
    """
    return (
        '<g class="cart-crate anim carts" opacity="0"><g transform="translate('
        f'{LAND_X - carts.CART_STOP_X:.2f} {LAND_Y - RAIL_TOP:g})">'
        f"{crate_shape()}</g></g>"
    )


def hopper() -> tuple[list[str], list[str]]:
    """
    The hopper: its stand, drawn behind the crates, and its bin and gate, over them.

    Returns:
        tuple[list[str], list[str]]: SVG lines for each.
    """
    x, top = HOPPER_X, GATE_Y - FUNNEL_H - BIN_H
    shoulder = GATE_Y - FUNNEL_H
    body = (
        f"M{x - BIN_HALF:g} {top:g} H{x + BIN_HALF:g} V{shoulder:g}"
        f" L{x + OUTLET_HALF + 6:g} {GATE_Y - 16:g} V{GATE_Y:g}"
        f" H{x - OUTLET_HALF - 6:g} V{GATE_Y - 16:g} L{x - BIN_HALF:g} {shoulder:g} Z"
    )
    bands = " ".join(
        f"M{x - BIN_HALF + 10:g} {y:g} H{x + BIN_HALF - 10:g}"
        for y in (top + 34, top + 68)
    )
    rivets = "".join(
        f'<circle cx="{cx:g}" cy="{shoulder - 12:g}" r="4" fill="{BG}"/>'
        for cx in (x - BIN_HALF + 16, x, x + BIN_HALF - 16)
    )
    hx, hy = HINGE
    stand = [
        '<g class="hopper-stand">',
        (
            f'  <path d="M{POST_X:g} {top + 20:g} V{GROUND - 14:g} M{x + BIN_HALF:g}'
            f" {top + 40:g} H{POST_X:g} M{x + BIN_HALF:g} {shoulder:g}"
            f' L{POST_X:g} {top + 40:g}" fill="none" stroke="{BLACK}" stroke-width="14"'
            ' stroke-linejoin="round"/>'
        ),
        "</g>",
    ]
    front = [
        '<g class="hopper">',
        f'  <path class="hopper-bin" d="{body}" fill="{BLACK}"/>',
        (
            f'  <rect x="{x - BIN_HALF - 6:g}" y="{top - 6:g}"'
            f' width="{2 * BIN_HALF + 12:g}" height="12" rx="4" fill="{BLACK}"/>'
        ),
        f'  <path d="{bands}" fill="none" stroke="{BG}" stroke-width="3"/>{rivets}',
        (
            f'  <g class="hopper-gate anim gate"><rect x="{hx:g}" y="{hy:g}"'
            f' width="{2 * OUTLET_HALF:g}" height="{GATE_T:g}" fill="{BLACK}"/></g>'
        ),
        f'  <circle cx="{hx:g}" cy="{hy + GATE_T / 2:g}" r="5" fill="{BG}"/>',
        "</g>",
    ]
    return stand, front


def crates() -> tuple[list[str], list[str], list[str], list[str]]:
    """
    The hopper, its gate and the crates (#1392).

    Returns:
        tuple[list[str], list[str], list[str], list[str]]: CSS rules; the
        hopper's stand, drawn behind the crates; the crates, drawn behind the
        carts; and the hopper's bin and gate, drawn over the crates. The crate
        each cart carries is ``cart_crate()``, drawn in the cart.
    """
    check_crates()
    css = [
        crate_keyframes(),
        gate_keyframes(),
        cart_load_keyframes(),
        f".machine .anim.gate {{ animation-duration: {CRATE_TURN:g}s; }}",
        ".crate { animation-name: crate-run; }",
        *(
            # Crate n runs (n - 1) turns behind crate 1: a delay of (n - 1) turns,
            # less a whole cycle, so it is already on its way when the page opens.
            f".crate.c{n} {{ animation-delay:"
            f" {((n - 1) * CRATE_TURN - CRATE_CYCLE):g}s; }}"
            for n in range(2, CRATES + 1)
        ),
        (
            ".hopper-gate { animation-name: hopper-gate; transform-origin:"
            f" {HINGE[0]:g}px {HINGE[1]:g}px; }}"
        ),
        ".cart-crate { animation-name: cart-load; }",
        *(
            f".cart.c{n} .cart-crate {{ animation-delay:"
            f" {-(n - 1) * carts.CART_TURN:g}s; }}"
            for n in range(2, carts.CARTS + 1)
        ),
    ]
    rest = f"translate({HOPPER_X:g} {GATE_Y - CRATE_HALF:g})"
    moving = [
        '<g class="crates">',
        # Without animations each crate waits in the hopper, out of sight.
        *(
            f'  <g class="crate c{n} anim" transform="{rest}">{crate_shape()}</g>'
            for n in range(1, CRATES + 1)
        ),
        "</g>",
    ]
    stand, front = hopper()
    return css, stand, moving, front
