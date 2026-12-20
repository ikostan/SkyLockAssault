# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_loading_machine_pump_conveyor.py

"""
Checks for the loading-screen pump (#1383, #1385) and conveyor (#1384).

The pump's crank is checked through its module; for the conveyor and its drive
belt they check the geometry and speeds read back from the written page, not
the generator's own constants.
"""

import math
import re
from collections.abc import Sequence
from types import ModuleType
from xml.etree import ElementTree

import pytest

from tests.ci.loading_machine_helpers import (
    dash_pattern,
    keyframe_end,
    machine_svg,
    path_commands,
    path_length,
    turning_centre,
    written_css,
)

# ---------------------------------------------------------------- pump


def test_pump_does_one_stroke_per_gear_turn(pump_part: ModuleType) -> None:
    """
    The crank pin is back where it started after one gear turn, and the piston moves.
    """
    start = pump_part.crank(0)
    end = pump_part.crank(pump_part.PERIOD)
    half = pump_part.crank(pump_part.PERIOD / 2)

    assert start == pytest.approx(end)
    assert abs(half[2] - start[2]) > 100


@pytest.mark.parametrize(
    ("seconds", "pin_offset"),
    [
        (1 / 3, (-95, 0)),
        (11 / 6, (0, 95)),
        (10 / 3, (95, 0)),
        (29 / 6, (0, -95)),
    ],
    ids=["left", "bottom", "right", "top"],
)
def test_crank_tracks_gear_and_keeps_rod_length(
    pump_part: ModuleType, seconds: float, pin_offset: tuple[int, int]
) -> None:
    """The pin follows gear 1 counter-clockwise; the rod stays on the piston."""
    gear_x, axis_y = 280.4, 265
    pin_x, pin_y, piston_x = pump_part.crank(seconds)
    dx, dy = pin_offset

    assert (pin_x, pin_y) == pytest.approx((gear_x + dx, axis_y + dy))
    assert piston_x < pin_x, "the piston must stay on the cylinder side of the pin"
    assert math.hypot(pin_x - piston_x, pin_y - axis_y) == pytest.approx(420)


def test_pump_puts_out_a_steam_cloud(pump_part: ModuleType) -> None:
    """
    Six puffs rise from the chimney each stroke, staggered within the 6 s turn (#1385).
    """
    svg, css = machine_svg(), written_css()
    puffs = re.findall(
        r'<circle class="pump-(puff|steam) anim[^"]*" cx="(-?[\d.]+)" cy="(-?[\d.]+)" '
        r'r="([\d.]+)" fill="#5a5a5a"/>',
        svg,
    )
    delays = [
        float(seconds)
        for seconds in re.findall(
            r"\.pump-steam\.s\d \{ animation-delay: (-[\d.]+)s; \}", css
        )
    ]
    chimney_x = pump_part.CYL_X0 + 73

    assert len(puffs) == 6, puffs
    assert all(abs(float(cx) - chimney_x) <= 15 for _, cx, _, _ in puffs)
    assert len(delays) == 4 and len(set(delays)) == 4
    assert all(-pump_part.PERIOD < delay < 0 for delay in delays)
    assert (
        ".pump-steam { animation-name: pump-puff;" in css
    ), "they rise like the first two"


# ---------------------------------------------------------------- conveyor


GEAR_5 = (1100.5, 653.0, 92.2)
"""
Gear 5's centre and tip radius, measured from its traced path; it turns
counter-clockwise.
"""


def test_conveyor_belt_runs_at_gear_5_tip_speed(conveyor_part: ModuleType) -> None:
    """
    The belt's marks move at gear 5's tip speed (2 pi x 92.2 / 6 s), as its teeth rest
    on it.
    """
    period = conveyor_part.PERIOD
    tip_speed = 2 * math.pi * GEAR_5[2] / period

    belt_speed = -keyframe_end("belt-run", "stroke-dashoffset") / period

    assert tip_speed == pytest.approx(96.55, abs=0.01)
    assert belt_speed == pytest.approx(tip_speed, abs=0.01)


def test_rollers_turn_three_times_per_gear_turn_at_belt_speed(
    conveyor_part: ModuleType,
) -> None:
    """
    Rollers turn clockwise, 3 times per gear turn, with their rims at the belt's speed.
    """
    degrees = keyframe_end("roller-turn", "rotate")
    top = path_commands("belt-marks")[1][1][1]
    roller_y = turning_centre("conveyor-roller.left")[1]
    # The belt's centre line runs half the belt's thickness above the roller's rim.
    roller_r = roller_y - top - conveyor_part.BELT_T / 2

    rim_speed = math.radians(degrees) * roller_r / conveyor_part.PERIOD

    assert degrees == 1080, "positive rotate() is clockwise on screen"
    assert rim_speed == pytest.approx(
        -keyframe_end("belt-run", "stroke-dashoffset") / conveyor_part.PERIOD, abs=0.05
    )


def test_drive_belt_runs_at_the_same_speed_on_both_pulleys(
    conveyor_part: ModuleType,
) -> None:
    """
    Gear 5's pulley (r 45) and the roller's (r 15) move the drive belt at one speed.
    """
    period = conveyor_part.PERIOD
    radii = sorted(
        {
            numbers[0]
            for command, numbers in path_commands("drive-marks")
            if command == "A"
        }
    )
    roller_pulley, gear_pulley = radii
    gear_degrees = keyframe_end("drive-pulley", "rotate")
    roller_degrees = keyframe_end("roller-turn", "rotate")

    gear_rim = math.radians(abs(gear_degrees)) * gear_pulley / period
    roller_rim = math.radians(roller_degrees) * roller_pulley / period
    belt = -keyframe_end("drive-run", "stroke-dashoffset") / period

    assert (roller_pulley, gear_pulley) == (15, 45)
    assert gear_degrees == -360, "gear 5's pulley turns counter-clockwise with gear 5"
    assert gear_rim == pytest.approx(roller_rim, abs=0.01)
    assert belt == pytest.approx(gear_rim, abs=0.01)


@pytest.mark.parametrize(
    ("css_class", "animation"),
    [("belt-marks", "belt-run"), ("drive-marks", "drive-run")],
    ids=["conveyor-belt", "drive-belt"],
)
def test_belt_marks_loop_without_a_seam(css_class: str, animation: str) -> None:
    """
    Each belt is a whole number of mark pairs long, and moves whole pairs per gear turn.
    """
    steps = path_commands(css_class)
    pattern = dash_pattern(css_class)
    pairs_round = path_length(steps) / pattern
    last = [numbers[-2:] for command, numbers in steps if command in "LA"][-1]

    # The belt closes on itself: Z adds no segment, so no mark is cut short there
    # (Sourcery, #1393). _path_length counts a Z segment anyway.
    assert steps[-1][0] == "Z"
    assert last == pytest.approx(steps[0][1], abs=0.01)
    pairs_per_turn = -keyframe_end(animation, "stroke-dashoffset") / pattern

    assert pairs_round == pytest.approx(round(pairs_round), abs=0.01)
    assert pairs_per_turn == pytest.approx(round(pairs_per_turn), abs=0.01)


def test_belt_roller_and_pulley_cycles_divide_12_s(conveyor_part: ModuleType) -> None:
    """Every new part repeats a whole number of times in 12 s, so the scene loops."""
    period = conveyor_part.PERIOD
    cycles = {
        "belt marks": (
            period
            * dash_pattern("belt-marks")
            / -keyframe_end("belt-run", "stroke-dashoffset")
        ),
        "drive marks": (
            period
            * dash_pattern("drive-marks")
            / -keyframe_end("drive-run", "stroke-dashoffset")
        ),
        "rollers": period * 360 / keyframe_end("roller-turn", "rotate"),
        "gear 5 pulley": period * 360 / abs(keyframe_end("drive-pulley", "rotate")),
    }

    for part, seconds in cycles.items():
        repeats = 12 / seconds
        assert repeats == pytest.approx(
            round(repeats), abs=1e-3
        ), f"{part}: {seconds} s"


def test_drive_belt_is_crossed_and_tangent_to_both_pulleys() -> None:
    """
    Both runs are internal tangents that cross, and the belt runs the way the pulleys
    turn.
    """
    # M p1, L q1, A (round the roller to q2), L p2, A (round gear 5 back to p1), Z
    (_, p1), (_, q1), (_, roller_arc), (_, p2), (_, gear_arc), _ = path_commands(
        "drive-marks"
    )
    q2 = roller_arc[5:7]
    gear = GEAR_5[:2]
    roller = turning_centre("conveyor-roller.left")

    def unit(start: Sequence[float], end: Sequence[float]) -> tuple[float, float]:
        """Unit vector from start to end."""
        length = math.dist(start, end)
        return (end[0] - start[0]) / length, (end[1] - start[1]) / length

    def dot(u: Sequence[float], v: Sequence[float]) -> float:
        """Dot product of two 2D vectors."""
        return u[0] * v[0] + u[1] * v[1]

    # The belt runs p1 -> q1 and q2 -> p2; p1 and p2 touch gear 5's pulley, q1 and q2
    # the roller's.
    for gear_point, roller_point, run in (
        (p1, q1, unit(p1, q1)),
        (p2, q2, unit(q2, p2)),
    ):
        assert math.dist(gear_point, gear) == pytest.approx(45, abs=0.02)
        assert math.dist(roller_point, roller) == pytest.approx(15, abs=0.02)
        assert (
            abs(dot(run, unit(gear, gear_point))) < 1e-3
        ), "tangent to gear 5's pulley"
        assert (
            abs(dot(run, unit(roller, roller_point))) < 1e-3
        ), "tangent to the roller's"

    # Crossed: the two runs meet between the pulleys, inside both runs.
    d1, d2 = unit(p1, q1), unit(q2, p2)
    cross = d1[0] * d2[1] - d1[1] * d2[0]
    along_1 = ((q2[0] - p1[0]) * d2[1] - (q2[1] - p1[1]) * d2[0]) / cross
    along_2 = ((q2[0] - p1[0]) * d1[1] - (q2[1] - p1[1]) * d1[0]) / cross
    assert 0 < along_1 < math.dist(p1, q1)
    assert 0 < along_2 < math.dist(q2, p2)

    # y points down: a point at angle a on a wheel turning counter-clockwise on
    # screen moves along (sin a, -cos a), and clockwise along (-sin a, cos a).
    a = math.atan2(p1[1] - gear[1], p1[0] - gear[0])
    b = math.atan2(q1[1] - roller[1], q1[0] - roller[0])
    assert dot(d1, (math.sin(a), -math.cos(a))) == pytest.approx(1, abs=1e-3)
    assert dot(d1, (-math.sin(b), math.cos(b))) == pytest.approx(1, abs=1e-3)
    assert (roller_arc[0], roller_arc[4]) == (15, 1), "round the roller clockwise"
    assert (gear_arc[0], gear_arc[4]) == (45, 0), "round gear 5 counter-clockwise"


def test_gear_5_rests_on_the_belt_between_the_rollers(
    conveyor_part: ModuleType,
) -> None:
    """The belt's top face is level with gear 5's bottom tip, and its top runs right."""
    (_, start), (_, end), *_ = path_commands("belt-marks")
    left, right = (
        turning_centre("conveyor-roller.left"),
        turning_centre("conveyor-roller.right"),
    )

    assert start[1] == end[1], "the top run is level"
    assert start[1] - conveyor_part.BELT_T / 2 == pytest.approx(
        sum(GEAR_5[1:]), abs=0.01
    )
    assert end[0] > start[0], "the path, and so its marks, runs right along the top"
    assert (start[0], end[0]) == pytest.approx((left[0], right[0]), abs=0.01)
    assert left[0] + 30 < GEAR_5[0] < right[0], "gear 5 sits over the belt"
    assert left[1] == right[1]


def test_conveyor_stands_on_the_ground_inside_the_view(
    generator: ModuleType, conveyor_part: ModuleType
) -> None:
    """Legs and base end on the ground line, inside the gears' viewBox."""
    svg = machine_svg().split('<g class="conveyor">', 1)[1]
    legs = re.search(
        r'<path d="(M[^"]+)" fill="none" stroke="#000" stroke-width="14"/>', svg
    )
    base = re.search(
        r'<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="14" rx="7"', svg
    )
    assert legs and base
    feet = [float(y) for y in re.findall(r"L[\d.]+ ([\d.]+)", legs.group(1))]
    x, y, width = (float(v) for v in base.groups())
    left, top, view_width, view_height = generator.VIEW

    assert feet == [conveyor_part.GROUND - 7] * 2, "feet sit in the base"
    assert y + 14 == conveyor_part.GROUND
    assert left <= x and x + width <= left + view_width
    assert conveyor_part.GROUND <= top + view_height


@pytest.mark.parametrize(
    ("distance", "expected_length"),
    [(60.0, 120 * math.pi), (120.0, 80 * math.pi + 120 * math.sqrt(3))],
    ids=["touching-pulleys", "separate-pulleys"],
)
def test_crossed_belt_length(
    conveyor_part: ModuleType, distance: float, expected_length: float
) -> None:
    """At contact the tangents vanish; at twice that spacing the wrap is 240°."""
    assert conveyor_part.crossed_belt_length(distance) == pytest.approx(expected_length)


def test_left_roller_rejects_an_unreachable_mark_count(
    conveyor_part: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A shorter belt cannot reach between the axles at their fixed heights."""
    monkeypatch.setattr(conveyor_part, "X_LEFT_NOMINAL", conveyor_part.G5[0])
    minimum_length = conveyor_part.crossed_belt_length(
        conveyor_part.ROLLER_Y - conveyor_part.G5[1]
    )
    # The nearest count is eight, but eight pairs are shorter than the minimum.
    monkeypatch.setattr(conveyor_part, "DRIVE_PATTERN", minimum_length / 8.2)

    with pytest.raises(ValueError, match="whole mark pairs left of gear 5"):
        conveyor_part.place_left_roller()


@pytest.mark.parametrize(
    ("nominal", "expected_x"),
    [(1706.0, 1688.53), (1707.0, 1724.74)],
    ids=["round-down", "round-up"],
)
def test_right_roller_uses_the_nearest_seamless_position(
    conveyor_part: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    nominal: float,
    expected_x: float,
) -> None:
    """Nominals on either side of the midpoint snap to the 21 or 22 pair loop."""
    monkeypatch.setattr(conveyor_part, "X_RIGHT_NOMINAL", nominal)

    assert conveyor_part.place_right_roller() == pytest.approx(expected_x, abs=0.01)


@pytest.mark.parametrize(
    ("group_class", "mark_class", "layer_count"),
    [("conveyor", "belt-marks anim", 2), ("drive", "drive-marks anim", 3)],
    ids=["conveyor-belt", "drive-belt"],
)
def test_belt_marks_follow_the_painted_belt(
    generator: ModuleType, group_class: str, mark_class: str, layer_count: int
) -> None:
    """
    The closed belt silhouette and its moving marks share a path and paint in order.
    """
    _, svg = generator.conveyor()
    machine = ElementTree.fromstring("<svg>" + "".join(svg) + "</svg>")
    group = machine.find(f"./g[@class='{group_class}']")
    assert group is not None
    belt_layers = [
        path for path in group.findall("path") if path.attrib["d"].endswith("Z")
    ]

    assert len(belt_layers) == layer_count
    marks = belt_layers[-1]
    assert marks.get("class") == mark_class
    assert all(path.attrib["d"] == marks.attrib["d"] for path in belt_layers[:-1])
    assert all(
        float(lower.attrib["stroke-width"]) > float(upper.attrib["stroke-width"])
        for lower, upper in zip(belt_layers, belt_layers[1:])
    )
