# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_loading_machine_tear.py

"""
Checks for the loading-screen oil tear from Godot's right eye onto gear 1 (#1385).

They read the tear's timeline, place and look back from the written page, except
where a test names the tear's module.
"""

import math
import re
from types import ModuleType
from xml.etree import ElementTree

import pytest

from tests.ci.loading_machine_helpers import keyframe_stops, machine_svg, written_css

TEAR_EYE, TEAR_DRIP, TEAR_LAND = (-24, -610), (204, -296), (204, 150)
"""
Where the tear forms (its tip), drips and lands, in the gears ``<svg>``'s units.
The drips and lands points are #1385's; the start moved from #1385's (55, -585),
below the eye's ring, to 7 o'clock on the ring, and the drop hangs from it.
"""


TEAR_TIP = 48
"""How far the drop's tip is above its origin: its path starts at ``M0 -48``."""


GEAR_1 = (280.4, 265.0, 149.3)
"""Gear 1's centre and tip radius, measured from its traced path."""


TRANSLATE_SCALE = re.compile(
    r"transform: translate\((-?[\d.]+)px, (-?[\d.]+)px\) scale\((-?[\d.]+),"
    r" (-?[\d.]+)\);"
)
"""The drop's transform at one stop: where it is and how it is stretched."""


def _tear_period() -> float:
    """Seconds per tear, from the written CSS."""
    match = re.search(
        r"\.machine \.anim\.tear \{ animation-duration: ([\d.]+)s; \}", written_css()
    )
    assert match, "no animation-duration for the tear"
    return float(match.group(1))


def _drop_at(seconds: float) -> tuple[float, float, float, float]:
    """
    The drop's place and stretch at the tear-drop stop for a time.

    Args:
        seconds: Seconds into the tear's cycle; a stop must sit there.

    Returns:
        tuple[float, float, float, float]: x, y, x scale and y scale.
    """
    percent = 100 * seconds / _tear_period()
    for stops, declarations in keyframe_stops("tear-drop"):
        if any(stop == pytest.approx(percent, abs=0.001) for stop in stops):
            match = TRANSLATE_SCALE.search(declarations)
            assert match, declarations
            x, y, sx, sy = (float(v) for v in match.groups())
            return x, y, sx, sy
    raise AssertionError(f"no tear-drop stop at {seconds} s")


@pytest.mark.parametrize(
    "seconds",
    [0, 3.35, 3.36, 12],
    ids=["start", "impact", "burst", "end"],
)
def test_tear_stop_preserves_impact_and_burst_timing(
    generator: ModuleType, tear_part: ModuleType, seconds: float
) -> None:
    """
    A time in the tear's cycle becomes a stop the browser keeps, at that time to within
    1 ms (#1385).
    """
    stop = tear_part.tear_stop(seconds)
    percent = float(stop[:-1])

    assert generator.STOP.fullmatch(stop), f"{stop!r} is not a percentage stop"
    assert 0 <= percent <= 100
    assert percent / 100 * tear_part.TEAR_PERIOD == pytest.approx(seconds, abs=0.001)


def test_tear_stop_keeps_impact_and_burst_apart(tear_part: ModuleType) -> None:
    """
    The landing and the splash's burst, 10 ms apart, get two stops in that order; the
    cycle runs 0% to 100% (#1385).
    """
    impact = float(tear_part.tear_stop(tear_part.TEAR_HIT)[:-1])
    burst = float(tear_part.tear_stop(tear_part.TEAR_HIT + 0.01)[:-1])

    assert impact < burst, "the two stops must not round into one"
    assert float(tear_part.tear_stop(0)[:-1]) == 0
    assert float(tear_part.tear_stop(tear_part.TEAR_PERIOD)[:-1]) == 100


def test_oil_tear_cycle_divides_12_s(generator: ModuleType) -> None:
    """
    One tear every 12 s: two gear turns, so the scene still loops every 12 s (#1385).
    """
    period = _tear_period()
    tear_parts = re.findall(r'class="(tear-[\w-]+[^"]*)"', machine_svg())

    assert period == 12
    assert period % generator.PERIOD == 0
    assert len(tear_parts) == 6, tear_parts
    assert all("anim tear" in classes for classes in tear_parts), tear_parts


def test_oil_tear_follows_its_timeline() -> None:
    """
    Forms on the eye by 0.8 s, waits, hangs at the face's edge at 2.6 s, lands on gear 1
    at 3.35 s.
    """
    ex, ey = TEAR_EYE
    assert _drop_at(0) == (ex, ey, 0, 0), "the drop starts as a point at its tip"
    assert _drop_at(0.8) == (ex, ey + TEAR_TIP, 1, 1), "it hangs below its tip"
    assert _drop_at(1.2) == (ex, ey + TEAR_TIP, 1, 1)
    assert _drop_at(2.6) == (*TEAR_DRIP, 1, 1)
    x, y, sx, sy = _drop_at(2.9)
    assert x == TEAR_DRIP[0] and y > TEAR_DRIP[1] and sy > 1 > sx, "it stretches"
    assert _drop_at(3.35)[:2] == TEAR_LAND
    x, y, sx, sy = _drop_at(3.41)
    assert (x, y) == TEAR_LAND and sx > 1 > sy, "it flattens where it lands"


@pytest.mark.parametrize(
    ("times", "tip"),
    [((0, 0.8, 1.2), TEAR_EYE), ((2.6, 2.9), (204, -296 - TEAR_TIP))],
    ids=["forming-under-the-eye", "hanging-from-the-face"],
)
def test_oil_tear_tip_stays_still_before_it_drops(
    times: tuple[float, ...], tip: tuple[float, float]
) -> None:
    """
    While the drop grows, and while it stretches at the face's edge, its tip doesn't
    move.
    """
    for seconds in times:
        x, y, _, sy = _drop_at(seconds)
        assert (x, y - TEAR_TIP * sy) == pytest.approx(tip, abs=1e-6), f"{seconds} s"


def test_oil_tear_tip_is_the_drop_path_start(tear_part: ModuleType) -> None:
    """The tip the keyframes hold still is where the drop's path starts."""
    assert tear_part.TEAR_DROP.startswith(f"M0 -{TEAR_TIP} ")
    assert tear_part.TEAR_TIP == TEAR_TIP


def test_oil_tear_stops_are_in_order_and_speed_up() -> None:
    """
    Stops run forward in time; the fall speeds up (ease-in). The run down the cheek is
    computed (#1385).
    """
    stops = keyframe_stops("tear-drop")
    times = [stop for selectors, _ in stops for stop in selectors]
    eased = [
        selectors[0] * _tear_period() / 100
        for selectors, declarations in stops
        if "animation-timing-function: cubic-bezier(0.55, 0, 1, 0.45)" in declarations
    ]

    assert times == sorted(times) and times[0] == 0 and times[-1] == 100
    assert eased == pytest.approx([2.9], abs=0.001)


def test_oil_tear_speeds_up_all_the_way_down_the_cheek() -> None:
    """
    From 1.2 s to 2.6 s the drop gets faster on every step, from rest, with no sudden
    slow-down (Sourcery, #1397).
    """
    period = _tear_period()
    run = []
    for stops, declarations in keyframe_stops("tear-drop"):
        seconds = stops[0] * period / 100
        if 1.2 - 0.001 <= seconds <= 2.6 + 0.001:
            match = TRANSLATE_SCALE.search(declarations)
            assert match and "animation-timing-function" not in declarations
            run.append((seconds, float(match.group(1)), float(match.group(2))))
    speeds = [math.dist(a[1:], b[1:]) / (b[0] - a[0]) for a, b in zip(run, run[1:])]

    assert len(run) >= 20, "the run is computed, not one eased stop"
    assert speeds[0] < 0.05 * speeds[-1], "it starts from rest"
    assert all(b > a for a, b in zip(speeds, speeds[1:])), [round(v) for v in speeds]
    assert run[-1][1:] == pytest.approx(TEAR_DRIP, abs=0.01)


def test_oil_tear_lands_on_gear_1() -> None:
    """
    The written landing spot is on gear 1, inside its teeth, straight below the drip
    point.
    """
    land = _drop_at(3.35)[:2]
    drip = _drop_at(2.6)[:2]

    assert math.dist(land, GEAR_1[:2]) < GEAR_1[2]
    assert land[1] < GEAR_1[1], "it lands on the gear's top half"
    assert drip[0] == land[0] and drip[1] < land[1], "it falls straight down"


def test_oil_tear_drop_hides_between_tears() -> None:
    """
    After it lands the drop stays invisible (opacity 0, no size) until the next tear
    forms.
    """
    stops = keyframe_stops("tear-drop")
    landed = [
        (selectors, declarations)
        for selectors, declarations in stops
        if selectors[0] * _tear_period() / 100 > 3.35 + 0.001
    ]

    assert landed and all("opacity: 0;" in declarations for _, declarations in landed)
    assert "scale(0, 0)" in stops[-1][1] and "scale(0, 0)" in stops[0][1]


def test_oil_tear_splash_bursts_when_the_drop_lands() -> None:
    """
    Five black droplets with grey outlines burst out at 3.35 s, at most about 110 units,
    and fade in 0.55 s.
    """
    droplets = re.findall(
        r'<circle class="tear-splash s(\d) anim tear" cx="([\d.-]+)" cy="([\d.-]+)" '
        r'r="([\d.]+)" fill="#000" stroke="#3d3d3d" stroke-width="4"/>',
        machine_svg(),
    )
    period = _tear_period()

    assert [int(r) for *_, r in droplets] == [11, 10, 10, 11, 8]
    for number, cx, cy, _ in droplets:
        assert (float(cx), float(cy)) == TEAR_LAND
        stops = keyframe_stops(f"tear-splash-{number}")
        hidden, shown, gone = stops[0], stops[1], stops[2]
        assert "opacity: 0;" in hidden[1] and hidden[0][
            -1
        ] * period / 100 == pytest.approx(3.35, abs=0.001)
        assert "opacity: 1;" in shown[1] and "translate(0px, 0px)" in shown[1]
        assert gone[0][0] * period / 100 == pytest.approx(3.35 + 0.55, abs=0.001)
        assert gone[0][-1] == 100 and "opacity: 0;" in gone[1]
        flown = re.search(r"translate\((-?[\d.]+)px, (-?[\d.]+)px\)", gone[1])
        assert flown and 0 < math.hypot(*map(float, flown.groups())) <= 110
        assert float(flown.group(2)) < 0, "droplets fly up from the gear"


def test_oil_tear_is_black_and_drawn_last(generator: ModuleType) -> None:
    """
    The drop is black with a grey outline and shine, and the tear is the machine's top
    layer.
    """
    machine = ElementTree.fromstring("\n".join(generator.build_parts()))
    layers = list(machine)
    tear = layers[-1]
    drop = tear[-1]
    path, shine = drop

    assert tear.get("class") == "oil-tear"
    assert drop.get("class") == "tear-drop anim tear", "the drop goes over its splash"
    assert (path.get("fill"), path.get("stroke"), path.get("stroke-width")) == (
        "#000",
        "#3d3d3d",
        "4",
    )
    assert (
        path.get("d")
        == "M0 -48 C11 -25 28 -4 28 14 A28 28 0 0 1 -28 14 C-28 -4 -11 -25 0 -48 Z"
    )
    assert (shine.tag, shine.get("fill")) == ("ellipse", "#3d3d3d")
    assert [shine.get(k) for k in ("cx", "cy", "rx", "ry")] == ["-11", "7", "5.5", "10"]
