# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_loading_machine_railway.py

"""
Checks for the loading-screen carts, rails, tunnels and shutters (#1390).

They read the carts' and shutters' keyframes and the railway's layout back from
the written page, not the generator's own constants, and follow both carts
through the 12 s scene: a stop under the conveyor's end every 2 s, only right
except one jump back per loop, that jump with both shutters down, shutters up
whenever a cart crosses an arch. Where a test names a module, it reads or
changes the railway's own code (``railway.py``, ``railway_timing.py``).
"""

import math
import re
from pathlib import Path
from types import ModuleType
from xml.etree import ElementTree

import pytest

from tests.ci.loading_machine_helpers import (
    PAGES,
    keyframe_stops,
    machine_svg,
    path_commands,
    written_css,
)

TRANSLATE = re.compile(r"transform: translate\((-?[\d.]+)px, (-?[\d.]+)px\);")
"""A ``translate()`` at one stop: x and y."""


ROTATE = re.compile(r"transform: rotate\((-?[\d.]+)deg\);")
"""A ``rotate()`` at one stop: degrees."""


JUMP = "animation-timing-function: steps(1, start);"
"""A stop that steps straight to the next one: the cart goes back unseen."""


def _duration(css_class: str) -> float:
    """
    Seconds per cycle of the machine's parts with a class, from the written CSS.

    Args:
        css_class: ``carts`` or ``shutters``.

    Returns:
        float: The ``animation-duration``.
    """
    match = re.search(
        rf"\.machine \.anim\.{css_class} \{{ animation-duration: ([\d.]+)s; \}}",
        written_css(),
    )
    assert match, f"no animation-duration for .anim.{css_class}"
    return float(match.group(1))


def _cart_delay() -> float:
    """Cart 2's ``animation-delay`` (cart and wheels), from the written CSS."""
    match = re.search(
        r"\.cart\.c2, \.cart\.c2 \.cart-wheel \{ animation-delay: (-[\d.]+)s; \}",
        written_css(),
    )
    assert match, "no animation-delay for cart 2"
    return float(match.group(1))


def _track(
    name: str, pattern: re.Pattern[str], group: int = 1
) -> list[tuple[float, float, bool]]:
    """
    One number through a written ``@keyframes`` rule.

    Args:
        name: Animation name.
        pattern: Matches the declaration that holds the number.
        group: The pattern's group with the number.

    Returns:
        list[tuple[float, float, bool]]: Each stop's percentage, the number, and
        whether the stop steps straight to the next one.
    """
    track = []
    for stops, declarations in keyframe_stops(name):
        match = pattern.search(declarations)
        assert match, f"{name}: {declarations}"
        for stop in stops:
            track.append((stop, float(match.group(group)), JUMP in declarations))
    return track


def _at(track: list[tuple[float, float, bool]], percent: float) -> float:
    """
    The number a track gives at a percentage, as the browser interpolates it.

    Args:
        track: From ``_track``.
        percent: 0 to 100.

    Returns:
        float: Linear between stops; after a stepping stop, the next stop's number.
    """
    for (p0, v0, step), (p1, v1, _) in zip(track, track[1:]):
        if p0 <= percent <= p1:
            if step and percent > p0:
                return v1
            return v0 if p1 == p0 else v0 + (v1 - v0) * (percent - p0) / (p1 - p0)
    raise AssertionError(f"{percent}% outside the track")


def _cart_x(seconds: float, number: int = 1) -> float:
    """
    A cart's centre x at a time on the page's clock, from the written CSS.

    Args:
        seconds: Seconds on the page's clock.
        number: 1 or 2; cart 2 runs with its ``animation-delay``.

    Returns:
        float: The cart's ``translate()`` x.
    """
    period = _duration("carts")
    local = (seconds - (_cart_delay() if number == 2 else 0)) % period
    return _at(_track("cart-run", TRANSLATE), 100 * local / period)


def _shutter_lift(side: str, seconds: float) -> float:
    """
    How far a shutter is pulled up at a time, in units (0 when down).

    Args:
        side: ``left`` or ``right``.
        seconds: Seconds on the page's clock.

    Returns:
        float: Minus the shutter's ``translate()`` y.
    """
    period = _duration("shutters")
    track = _track(f"shutter-{side}", TRANSLATE, 2)
    return -_at(track, 100 * (seconds % period) / period)


def _railway() -> dict[str, float]:
    """
    The railway's layout, read from the written SVG.

    Returns:
        dict[str, float]: Rail top, the rails' ends, each arch's opening and
        outer edges, the shutter's height, a cart's half width and the
        conveyor's end (the outer edge of its belt round the right roller).
    """
    machine = ElementTree.fromstring(machine_svg())
    rail = machine.find(".//rect[@class='rail']")
    insides = machine.findall(".//path[@class='tunnel-inside']")
    rims = machine.findall(".//g[@class='cart c1 anim carts']/rect")
    rings = [
        path
        for path in machine.findall("./g[@class='tunnels']/path")
        if path.get("fill") == "#000" and " H" in path.attrib["d"]
    ]
    panel = machine.find(".//g[@class='shutter left anim shutters']/rect")
    assert rail is not None and len(insides) == 2 and rims and len(rings) == 2
    assert panel is not None
    layout = {
        "rail_top": float(rail.attrib["y"]),
        "rail_left": float(rail.attrib["x"]),
        "rail_right": float(rail.attrib["x"]) + float(rail.attrib["width"]),
        "cart_half": float(rims[0].attrib["width"]) / 2,
        "lift": float(panel.attrib["height"]),
    }
    for side, inside, ring in zip(("left", "right"), insides, rings):
        opening = [
            float(n)
            for n in re.findall(r"M(-?[\d.]+) .* A(-?[\d.]+) ", inside.attrib["d"])[0]
        ]
        outer = re.match(r"M(-?[\d.]+) ", ring.attrib["d"])
        assert outer, ring.attrib["d"]
        layout[f"{side}_opening"] = opening[0]
        layout[f"{side}_centre"] = opening[0] + opening[1]
        layout[f"{side}_outer"] = float(outer.group(1))
    # The belt's centre line runs right along the top, then round the right
    # roller; the black belt under its marks is drawn that thick round it.
    _, (_, top_end), (_, arc), *_ = path_commands("belt-marks")
    belt = [
        path
        for path in machine.findall("./g[@class='conveyor']/path")
        if path.get("class") is None and path.attrib["d"].endswith("Z")
    ]
    assert len(belt) == 1
    layout["conveyor_end"] = (
        top_end[0] + arc[0] + float(belt[0].attrib["stroke-width"]) / 2
    )
    return layout


def _clock(step: float = 0.01) -> list[float]:
    """Times through the 12 s scene, ``step`` apart."""
    return [k * step for k in range(round(12 / step))]


def test_cart_and_shutter_cycles_divide_12_s() -> None:
    """
    Carts loop every 4 s, two of them 2 s apart; shutters every 2 s: the scene still
    loops every 12 s (#1390).
    """
    carts, shutters = _duration("carts"), _duration("shutters")

    assert (carts, shutters, _cart_delay()) == (4, 2, -2)
    for seconds in (carts, shutters):
        assert 12 / seconds == pytest.approx(round(12 / seconds), abs=1e-9)
    # Only the tear runs longer than one gear turn; nothing breaks the 12 s loop.
    assert {
        float(s) for s in re.findall(r"animation-duration: ([\d.]+)s", written_css())
    } == {6, 12, 4, 2}


@pytest.mark.parametrize(
    "name", ["cart-run", "cart-wheel", "shutter-left", "shutter-right"]
)
def test_railway_stops_run_forward_within_0_and_100_percent(name: str) -> None:
    """
    Each rule runs 0% to 100% in order: a stop past 100% is dropped, and in a draft sent
    a cart back (#1390).
    """
    stops = [stop for selectors, _ in keyframe_stops(name) for stop in selectors]

    assert stops[0] == 0 and stops[-1] == 100
    assert stops == sorted(stops) and len(set(stops)) == len(stops)


def test_a_cart_stops_under_the_conveyors_end_every_2_s() -> None:
    """
    Cart 1 stands under the conveyor's end from 0 to 0.8 s, cart 2 from 2 to 2.8 s, and
    none at 1 s or 3 s (#1390).
    """
    end = _railway()["conveyor_end"]

    for seconds in (0, 0.4, 0.8, 4, 4.8):
        assert _cart_x(seconds, 1) == pytest.approx(end, abs=0.01), seconds
    for seconds in (2, 2.4, 2.8):
        assert _cart_x(seconds, 2) == pytest.approx(end, abs=0.01), seconds
    for seconds in (1, 1.5, 3, 3.5):
        assert all(abs(_cart_x(seconds, n) - end) > 50 for n in (1, 2)), seconds


def test_carts_roll_right_and_never_overlap() -> None:
    """
    Seen or not, a cart only moves right, except one jump back per loop; two carts never
    overlap (#1390).
    """
    layout = _railway()
    for number in (1, 2):
        xs = [_cart_x(t, number) for t in _clock()]
        jumps = [(a, b) for a, b in zip(xs, xs[1:]) if b < a]
        # Twelve seconds hold three 4 s loops.
        assert len(jumps) == 3
        assert all(
            (a, b) == pytest.approx((layout["right_centre"], layout["left_centre"]))
            for a, b in jumps
        )
    for t in _clock():
        gap = abs(_cart_x(t, 1) - _cart_x(t, 2))
        assert gap >= 2 * layout["cart_half"], f"carts overlap at {t:.2f} s"


def test_carts_stay_on_the_rails_between_the_arches() -> None:
    """
    Each cart stands on the rails, never left of the left arch's middle or right of the
    right one's (#1390).
    """
    layout = _railway()
    track = _track("cart-run", TRANSLATE, 2)

    assert {y for _, y, _ in track} == {layout["rail_top"]}
    for t in _clock():
        for number in (1, 2):
            x = _cart_x(t, number)
            assert layout["left_centre"] <= x <= layout["right_centre"]
            assert layout["rail_left"] < x - layout["cart_half"]
            assert x + layout["cart_half"] < layout["rail_right"]


def test_a_cart_goes_back_only_while_both_shutters_are_down() -> None:
    """
    The jump from the right tunnel to the left one happens with both shutters down, for
    0.1 s around it (#1390).
    """
    period = _duration("carts")
    jumps = [stop for stop, _, step in _track("cart-run", TRANSLATE) if step]

    assert len(jumps) == 1, "one jump per loop"
    for number in (1, 2):
        start = jumps[0] * period / 100 + (_cart_delay() if number == 2 else 0)
        for seconds in (start - 0.1, start, start + 0.001, start + 0.1):
            for side in ("left", "right"):
                assert (
                    _shutter_lift(side, seconds) == 0
                ), f"cart {number}: {side} up at {seconds:.3f} s"


def test_shutters_are_up_while_a_cart_crosses_their_arch() -> None:
    """
    A shutter is fully up whenever a cart is part in and part out of its arch, and down
    at times (#1390).
    """
    layout = _railway()
    half = layout["cart_half"]
    for side in ("left", "right"):
        outer = (
            layout[f"{side}_outer"],
            2 * layout[f"{side}_centre"] - layout[f"{side}_outer"],
        )
        opening = (
            layout[f"{side}_opening"],
            2 * layout[f"{side}_centre"] - layout[f"{side}_opening"],
        )
        crossed = 0
        for t in _clock(0.005):
            for number in (1, 2):
                x = _cart_x(t, number)
                touches = x + half > outer[0] and x - half < outer[1]
                inside = x - half >= opening[0] and x + half <= opening[1]
                if touches and not inside:
                    crossed += 1
                    assert _shutter_lift(side, t) == pytest.approx(
                        layout["lift"]
                    ), f"{side} shutter not up at {t:.3f} s for cart {number}"
        assert crossed > 0, f"no cart crosses the {side} arch"
        assert (
            min(_shutter_lift(side, t) for t in _clock()) == 0
        ), f"{side} never closes"


def test_shutters_are_down_while_a_cart_waits_hidden() -> None:
    """
    In every loop each cart stands hidden in each tunnel for a while: in it, at rest,
    its shutter down (#1390).
    """
    layout = _railway()
    period = _duration("carts")
    for side in ("left", "right"):
        hidden = {
            (number, int(t // period))
            for t in _clock()
            for number in (1, 2)
            if _cart_x(t, number) == pytest.approx(layout[f"{side}_centre"])
            and _shutter_lift(side, t) == 0
        }

        assert hidden == {(n, loop) for n in (1, 2) for loop in range(3)}, side


def test_cart_wheels_turn_with_the_distance_rolled(railway_part: ModuleType) -> None:
    """
    Between stops each wheel turns the distance its cart rolls over its radius,
    clockwise going right (#1390).
    """
    xs, angles = _track("cart-run", TRANSLATE), _track("cart-wheel", ROTATE)
    wheel = re.search(
        r'<g class="cart-wheel anim carts"><circle r="([\d.]+)"', machine_svg()
    )
    assert wheel
    radius = float(wheel.group(1))

    assert [stop for stop, *_ in xs] == [stop for stop, *_ in angles]
    for (_, x0, step), (_, x1, _), (_, a0, _), (_, a1, _) in zip(
        xs, xs[1:], angles, angles[1:]
    ):
        if step:
            continue
        # Both are written to 2 decimals: up to 0.01 units off in x, 0.01 deg in angle.
        assert math.radians(a1 - a0) * radius == pytest.approx(x1 - x0, abs=0.02)
    assert radius == railway_part.WHEEL_R


def test_carts_run_behind_the_conveyor_and_the_arches(generator: ModuleType) -> None:
    """
    Rails and the tunnels' insides under the carts; shutters and arches over them; then
    the conveyor (#1390).
    """
    machine = ElementTree.fromstring("\n".join(generator.build_parts()))
    layers = [group.get("class") for group in machine]

    assert layers == [
        "pump",
        "railway",
        "carts",
        "tunnels",
        "conveyor",
        "drive",
        "oil-tear",
    ]
    for side in ("left", "right"):
        clip = machine.find(f".//clipPath[@id='shutter-clip-{side}']")
        clipped = machine.find(f".//g[@clip-path='url(#shutter-clip-{side})']")
        assert clip is not None and clipped is not None
        assert clipped[0].get("class") == f"shutter {side} anim shutters"


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"CART_OUT": 1.7}, "both shutters are down"),
        ({"CART_HALF": 500.0}, "carts overlap"),
        ({"ARCH_X": (850.0, 1500.0)}, "leaves the rails"),
    ],
    ids=["no-time-to-go-back", "carts-overlap", "past-the-right-arch"],
)
def test_railway_rejects_broken_timing(
    railway_part: ModuleType,
    railway_timing: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    changes: dict[str, object],
    message: str,
) -> None:
    """
    The generator stops, writing nothing, if carts or shutters can't keep #1390's rules.
    """
    for name, value in changes.items():
        monkeypatch.setattr(railway_timing, name, value)

    with pytest.raises(ValueError, match=message):
        railway_part.railway()


def test_railway_rejects_two_carts_in_the_left_tunnel(
    railway_timing: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    A cart sent back 2 s or more before it rolls out would wait in the left tunnel with
    the other one (#1390).
    """
    monkeypatch.setattr(
        railway_timing,
        "cart_jump",
        lambda: railway_timing.CART_OUT - railway_timing.CART_TURN,
    )

    with pytest.raises(ValueError, match="two carts would wait"):
        railway_timing.check_carts()


@pytest.mark.parametrize("cycle", [-1, 0, 1], ids=["previous", "current", "next"])
def test_cart_positions_at_the_tunnel_and_loop_boundaries(
    railway_timing: ModuleType, cycle: int
) -> None:
    """
    A hidden cart switches tunnels at the jump, also on wrapped clocks (CodeRabbit,
    #1430).
    """
    timing = railway_timing
    left, right = timing.ARCH_X
    jump = timing.cart_jump()
    offset = cycle * timing.CART_PERIOD

    assert timing.rolling(offset + timing.CART_IN + 0.001) is None
    assert timing.cart_x(offset + jump - 0.001) == right
    assert timing.cart_x(offset + jump + 0.001) == left
    # 1 ms into the roll out: exactly CART_OUT could wrap to just under it.
    assert timing.rolling(offset + timing.CART_OUT + 0.001) == pytest.approx(
        left, abs=0.01
    )
    assert timing.rolling(offset + timing.CART_PERIOD) == timing.CART_STOP_X


def test_left_shutter_keeps_rolling_up_across_the_turn_boundary(
    railway_timing: ModuleType,
) -> None:
    """Wrapping the shutter clock keeps its partly open position (CodeRabbit, #1430)."""
    timing = railway_timing
    start, fully_open, _, _ = timing.shutter_times()["left"]
    turn = timing.CART_TURN
    assert start < turn < fully_open

    for seconds in (turn - 0.01, turn, turn + 0.01):
        opening = timing.shutter_open("left", seconds)
        assert 0 < opening < 1
        assert opening == pytest.approx((seconds - start) / (fully_open - start))
        assert timing.shutter_open("left", seconds - turn) == pytest.approx(opening)


def test_moving_right_arch_retimes_only_right_shutter(
    railway_timing: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    A cart reaches and clears a farther right arch later in its roll (CodeRabbit,
    #1430).
    """
    timing = railway_timing
    before = timing.shutter_times()
    left, right = timing.ARCH_X
    monkeypatch.setattr(timing, "ARCH_X", (left, right + 30))

    after = timing.shutter_times()

    assert after["left"] == before["left"]
    assert all(new > old for old, new in zip(before["right"], after["right"]))


def test_cart_jump_uses_longest_gap_after_other_carts_pass(
    railway_timing: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    The other cart's shutter pass splits the time into two gaps (CodeRabbit, #1430).
    """
    timing = railway_timing
    monkeypatch.setattr(timing, "CART_IN", 1.0)
    # The right shutter's other pass occupies 1.125–1.5 s. Before the left
    # shutter starts at 1.9 s, the longer closed interval is 1.5–1.9 s.
    times = {
        "left": (1.9, 2.15, 2.25, 2.5),
        "right": (3.125, 3.25, 3.375, 3.5),
    }
    monkeypatch.setattr(timing, "shutter_times", lambda: times)

    assert timing.cart_jump() == pytest.approx(1.7)


@pytest.mark.parametrize("closed_for", [0.09, 0.10, 0.11])
def test_cart_jump_requires_at_least_a_tenth_of_a_second(
    railway_timing: ModuleType, monkeypatch: pytest.MonkeyPatch, closed_for: float
) -> None:
    """
    Both shutters down for exactly 0.1 s is enough; less is not (CodeRabbit, #1430).
    """
    timing = railway_timing
    monkeypatch.setattr(timing, "CART_IN", 0.0)
    times = {
        "left": (closed_for, closed_for + 0.25, 0.5, 0.75),
        "right": (1.0, 1.25, 1.5, 1.75),
    }
    monkeypatch.setattr(timing, "shutter_times", lambda: times)

    if closed_for < 0.10:
        with pytest.raises(ValueError, match="both shutters are down"):
            timing.cart_jump()
    else:
        assert timing.cart_jump() == pytest.approx(closed_for / 2)


def test_closed_shutter_panels_match_their_clips(generator: ModuleType) -> None:
    """
    A closed panel fills its clip exactly, with nothing outside it (CodeRabbit, #1430).
    """
    machine = ElementTree.fromstring("\n".join(generator.build_parts()))
    for side in ("left", "right"):
        clip = machine.find(f".//clipPath[@id='shutter-clip-{side}']/rect")
        panel = machine.find(f".//g[@class='shutter {side} anim shutters']/rect")
        assert clip is not None and panel is not None
        for attr in ("x", "y", "width", "height"):
            assert float(panel.attrib[attr]) == pytest.approx(float(clip.attrib[attr]))


def test_invalid_railway_timing_leaves_both_pages_untouched(
    generator: ModuleType,
    railway_timing: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """
    Write mode reports broken timing and leaves both stale pages (CodeRabbit, #1430).
    """
    pages = {}
    for source in PAGES:
        copy = tmp_path / source.name
        original = source.read_bytes()
        stale = original.replace(b'width="829"', b'width="828"', 1)
        assert stale != original
        copy.write_bytes(stale)
        pages[copy] = stale
    monkeypatch.setattr(railway_timing, "CART_OUT", 1.7)

    assert generator.main([str(page) for page in pages]) == 2
    assert "both shutters are down" in capsys.readouterr().err
    for page, stale in pages.items():
        assert page.read_bytes() == stale
