# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_loading_machine_crates.py

"""
Checks for the loading-screen hopper, its gate and the crates (#1392).

They read the crates', the gate's and the carts' keyframes and the layout back
from the written page, not the generator's own constants, and follow the three
crates through the 12 s scene: one leaves the hopper every 2 s through the open
gate, rides the belt at its speed, rolls over the right roller and drops into a
cart standing under the conveyor's end, which carries it into the right tunnel.
Where a test names a module, it reads or changes the crates' own code
(``crates.py``).
"""

import math
import re
from pathlib import Path
from types import ModuleType
from xml.etree import ElementTree

import pytest

from tests.ci.loading_machine_helpers import (
    PAGES,
    ROTATE,
    TRANSLATE,
    animation_duration,
    keyframe_end,
    keyframe_stops,
    keyframe_track,
    machine_svg,
    marked_block,
    path_commands,
    run_generator,
    track_at,
    written_css,
)

PLACE = re.compile(
    r"transform: translate\((-?[\d.]+)px, (-?[\d.]+)px\) rotate\((-?[\d.]+)deg\);"
)
"""A crate's ``translate()`` and ``rotate()`` at one stop: x, y and degrees."""


OPACITY = re.compile(r"opacity: ([\d.]+);")
"""An ``opacity`` at one stop."""


def _delay(selector: str) -> float:
    """
    A part's ``animation-delay``, from the written CSS; 0 when it has none.

    Args:
        selector: The rule's selector, e.g. ``.crate.c2``.

    Returns:
        float: Seconds.
    """
    match = re.search(
        rf"{re.escape(selector)} \{{ animation-delay: (-?[\d.]+)s; \}}", written_css()
    )
    return float(match.group(1)) if match else 0.0


def _turn() -> float:
    """Seconds per gear turn: the machine's default ``animation-duration``."""
    match = re.search(
        r"\.machine \.anim \{ animation-duration: ([\d.]+)s;", written_css()
    )
    assert match, "no default animation-duration"
    return float(match.group(1))


def _crate(seconds: float, number: int = 1) -> tuple[float, float, float]:
    """
    A crate's centre and turn at a time on the page's clock, from the written CSS.

    Args:
        seconds: Seconds on the page's clock.
        number: 1, 2 or 3; crates 2 and 3 run with their ``animation-delay``.

    Returns:
        tuple[float, float, float]: Centre x, centre y and degrees.
    """
    period = _turn()
    percent = 100 * ((seconds - _delay(f".crate.c{number}")) % period) / period
    return tuple(
        track_at(keyframe_track("crate-run", PLACE, group), percent)
        for group in (1, 2, 3)
    )


def _cart_x(seconds: float, number: int) -> float:
    """
    A cart's centre x at a time on the page's clock, from the written CSS.

    Args:
        seconds: Seconds on the page's clock.
        number: 1 or 2.

    Returns:
        float: The cart's ``translate()`` x.
    """
    period = animation_duration("carts")
    delay = _delay(".cart.c2, .cart.c2 .cart-wheel") if number == 2 else 0.0
    percent = 100 * ((seconds - delay) % period) / period
    return track_at(keyframe_track("cart-run", TRANSLATE), percent)


def _loaded(seconds: float, number: int) -> bool:
    """
    Whether a cart's crate shows at a time on the page's clock.

    Each ``cart-load`` stop holds its opacity until the next one
    (``steps(1, end)``).

    Args:
        seconds: Seconds on the page's clock.
        number: 1 or 2.

    Returns:
        bool: Its opacity is 1.
    """
    period = animation_duration("carts")
    percent = (
        100 * ((seconds - _delay(f".cart.c{number} .cart-crate")) % period) / period
    )
    shown = [
        float(OPACITY.search(declarations).group(1))
        for stops, declarations in keyframe_stops("cart-load")
        for stop in stops
        if stop <= percent
    ]
    return shown[-1] == 1


def _gate(seconds: float) -> float:
    """The gate's angle at a time on the page's clock: 0 shut, 90 open."""
    period = animation_duration("gate")
    return track_at(
        keyframe_track("hopper-gate", ROTATE), 100 * (seconds % period) / period
    )


def _layout() -> dict[str, float]:
    """
    The hopper's, belt's and carts' layout, read from the written SVG.

    Returns:
        dict[str, float]: The gate's hinge, top and outlet width; the crate's
        half side; the belt's top face, the right roller's centre and outer
        radius and the conveyor's end; a cart's rim height above the rails and
        the rails' top; where a crate sits in a cart.
    """
    machine = ElementTree.fromstring(machine_svg())
    gate = machine.find(".//g[@class='hopper-gate anim gate']/rect")
    crate = machine.find(".//g[@class='crate c1 anim']/rect")
    rim = machine.find(".//g[@class='cart c1 anim carts']/rect")
    rail = machine.find(".//rect[@class='rail']")
    load = re.search(
        r'<g class="cart-crate anim carts" opacity="0"><g transform="translate\('
        r'(-?[\d.]+) (-?[\d.]+)\)">',
        machine_svg(),
    )
    belt = [
        path
        for path in machine.findall("./g[@class='conveyor']/path")
        if path.get("class") is None and path.attrib["d"].endswith("Z")
    ]
    assert gate is not None and crate is not None and rim is not None
    assert rail is not None and load and len(belt) == 1
    # The belt's centre line runs right along the top, then round the right roller;
    # the black belt under its marks is drawn that thick round it.
    (_, (_, top)), (_, (x_right, _)), (_, arc), *_ = path_commands("belt-marks")
    half_belt = float(belt[0].attrib["stroke-width"]) / 2
    outer = arc[0] + half_belt
    return {
        "hinge_x": float(gate.attrib["x"]),
        "gate_y": float(gate.attrib["y"]),
        "outlet": float(gate.attrib["width"]),
        "half": float(crate.attrib["width"]) / 2,
        "belt_top": top - half_belt,
        "roller_x": x_right,
        "roller_y": top + arc[0],
        "outer": outer,
        "end": x_right + outer,
        "rim": -float(rim.attrib["y"]),
        "rail_top": float(rail.attrib["y"]),
        "load_x": float(load.group(1)),
        "load_y": float(load.group(2)),
    }


def _clock(step: float = 0.01) -> list[float]:
    """Times through the 12 s scene, ``step`` apart."""
    return [k * step for k in range(round(12 / step))]


def test_both_pages_are_up_to_date_with_the_crates() -> None:
    """``--check`` passes and both pages carry the same hopper and crates (#1392)."""
    result = run_generator("--check")
    parts = [
        marked_block(
            page.read_text(encoding="utf-8"),
            "<!-- LOADING-MACHINE:PARTS:START -->",
            "<!-- LOADING-MACHINE:PARTS:END -->",
        )
        for page in PAGES
    ]

    assert result.returncode == 0, result.stderr
    assert parts[0] == parts[1]
    for part in ('class="hopper"', 'class="crates"', 'class="cart-crate'):
        assert part in parts[0], part


def test_crates_run_one_gear_turn_2_s_apart() -> None:
    """
    Three crates on the 6 s gear turn, 2 s apart; gate every 2 s: the scene still loops
    every 12 s (#1392).
    """
    turn, gate = _turn(), animation_duration("gate")
    delays = [_delay(f".crate.c{n}") % turn for n in (1, 2, 3)]

    assert (turn, gate) == (6, 2)
    assert sorted(delays) == [0, 2, 4]
    assert _delay(".cart.c2 .cart-crate") == _delay(".cart.c2, .cart.c2 .cart-wheel")
    assert ".anim.crate" not in written_css(), "crates keep the gear turn"
    for seconds in (turn, gate):
        assert 12 / seconds == pytest.approx(round(12 / seconds), abs=1e-9)


@pytest.mark.parametrize("name", ["crate-run", "hopper-gate", "cart-load"])
def test_crate_stops_run_forward_within_0_and_100_percent(name: str) -> None:
    """Each rule runs 0% to 100% in order, no stop twice (#1392)."""
    stops = [stop for selectors, _ in keyframe_stops(name) for stop in selectors]

    assert stops[0] == 0 and stops[-1] == 100
    assert stops == sorted(stops) and len(set(stops)) == len(stops)


def test_a_crate_leaves_the_hopper_every_2_s_through_the_open_gate() -> None:
    """
    Each crate comes out under the gate once per run, the three 2 s apart, and the gate
    is fully open while a crate passes it (#1392).
    """
    layout = _layout()
    reach = layout["gate_y"] + layout["outlet"]
    outs = []
    for number in (1, 2, 3):
        below = [
            _crate(t, number)[1] + layout["half"] > layout["gate_y"] for t in _clock()
        ]
        outs.append(
            [
                t
                for t, now, before in zip(_clock(), below, [below[-1], *below])
                if now and not before
            ]
        )
        for t in _clock():
            x, y, _ = _crate(t, number)
            top = y - layout["half"]
            under_gate = abs(x - layout["hinge_x"] - layout["outlet"] / 2) < 0.01
            if (
                under_gate
                and top < reach
                and y + layout["half"] > layout["gate_y"]
            ):
                assert _gate(t) == pytest.approx(90), f"gate not open at {t:.2f} s"

    assert all(len(times) == 2 for times in outs), outs
    firsts = sorted(times[0] for times in outs)
    assert [b - a for a, b in zip(firsts, firsts[1:])] == pytest.approx(
        [2, 2], abs=0.02
    )
    assert min(_gate(t) for t in _clock()) == pytest.approx(0, abs=1e-9), "it shuts"


def test_crates_only_move_right_or_down_except_one_jump_back_per_run() -> None:
    """
    Seen or not, a crate never moves left or up, except once a run: from a cart back
    into the hopper (#1392).
    """
    layout = _layout()
    rest = (layout["hinge_x"] + layout["outlet"] / 2, layout["gate_y"] - layout["half"])
    for number in (1, 2, 3):
        places = [_crate(t, number) for t in _clock()]
        jumps = []
        for (x0, y0, _), (x1, y1, _) in zip(places, places[1:]):
            if x1 < x0 - 0.01 or y1 < y0 - 0.01:
                jumps.append(((x0, y0), (x1, y1)))
        # Twelve seconds hold two 6 s runs.
        assert len(jumps) == 2, jumps
        for landed, back in jumps:
            assert back == pytest.approx(rest)
            assert landed == pytest.approx(
                (
                    layout["end"] + layout["load_x"],
                    layout["rail_top"] + layout["load_y"],
                ),
                abs=0.01,
            )


def test_a_crate_rides_the_belt_at_the_belts_speed() -> None:
    """On the belt, a crate's bottom is on the belt's top and it moves at its speed."""
    layout = _layout()
    speed = -keyframe_end("belt-run", "stroke-dashoffset") / _turn()
    on_belt = layout["belt_top"] - layout["half"]
    rode = 0
    for t in _clock(0.05):
        (x0, y0, a0), (x1, y1, _) = _crate(t), _crate(t + 0.05)
        if y0 == pytest.approx(on_belt, abs=0.01) and y1 == pytest.approx(
            on_belt, abs=0.01
        ):
            rode += 1
            assert a0 == 0
            assert (x1 - x0) / 0.05 == pytest.approx(speed, rel=0.01), f"at {t:.2f} s"
            assert x1 <= layout["roller_x"] + 0.01
    # The ride takes about 4 s of each 6 s run.
    assert rode > 60


def test_a_crate_rolls_over_the_right_roller_on_the_belt() -> None:
    """Past the belt's flat top, a crate turns round the roller, face on the belt."""
    layout = _layout()
    rolled = 0
    for t in _clock(0.005):
        x, y, angle = _crate(t)
        if x > layout["roller_x"] + 0.01 and y < layout["roller_y"] - 0.01:
            rolled += 1
            centre = math.dist((x, y), (layout["roller_x"], layout["roller_y"]))
            assert centre == pytest.approx(layout["outer"] + layout["half"], abs=0.05)
            assert math.degrees(
                math.atan2(x - layout["roller_x"], layout["roller_y"] - y)
            ) == pytest.approx(angle, abs=0.6)
    assert rolled > 0


def test_a_crate_drops_into_a_cart_standing_under_the_conveyors_end() -> None:
    """
    A crate dips below the rim only while a cart stands under the conveyor's end, and it
    is in that cart when the cart's own crate shows (#1392).
    """
    layout = _layout()
    rim = layout["rail_top"] - layout["rim"]
    dropped = 0
    for t in _clock(0.005):
        for number in (1, 2, 3):
            x, y, _ = _crate(t, number)
            if y + layout["half"] * math.sqrt(2) > rim and x > layout["roller_x"]:
                dropped += 1
                carts = [
                    n for n in (1, 2) if _cart_x(t, n) == pytest.approx(layout["end"])
                ]
                assert carts, f"crate {number} dips into no cart at {t:.3f} s"
    assert dropped > 0


def test_a_cart_carries_its_crate_right_until_it_goes_back_unseen() -> None:
    """
    A cart's crate shows from the landing until the cart goes back, and while it shows
    the cart stands or moves right, never left (#1392).
    """
    layout = _layout()
    for number in (1, 2):
        times = [t for t in _clock() if _loaded(t, number)]
        assert times, f"cart {number} never loaded"
        xs = [_cart_x(t, number) for t in times]
        for (t0, x0), (t1, x1) in zip(zip(times, xs), zip(times[1:], xs[1:])):
            if t1 - t0 < 0.015:
                assert x1 >= x0 - 0.01, f"cart {number} goes left at {t1:.2f} s"
        # Loaded 3 times in 12 s, each while standing under the conveyor's end, as
        # a crate lands there; that crate stays over the cart's own for a moment,
        # so no frame shows neither.
        spot = (layout["end"] + layout["load_x"], layout["rail_top"] + layout["load_y"])
        starts = [t for k, t in enumerate(times) if k == 0 or t - times[k - 1] > 0.015]
        assert len(starts) == 3
        for start in starts:
            assert _cart_x(start, number) == pytest.approx(layout["end"])
            for t in (start, start + 0.02):
                assert any(
                    _crate(t, n)[:2] == pytest.approx(spot, abs=0.01) for n in (1, 2, 3)
                ), f"cart {number} loaded with no crate landed at {t:.2f} s"


def test_a_crate_looks_the_same_turned_a_quarter() -> None:
    """
    A crate lands a quarter turn round, so its shape must look the same turned 90 deg:
    the cart's crate then takes over unseen (#1392).
    """
    crate = re.search(
        r'<g class="crate c1 anim"[^>]*><rect x="(-?[\d.]+)" y="(-?[\d.]+)" width='
        r'"([\d.]+)" height="([\d.]+)"[^>]*/><path d="([^"]+)"',
        machine_svg(),
    )
    assert crate
    x, y, width, height = (float(crate.group(n)) for n in range(1, 5))
    points = {
        (float(a), float(b))
        for a, b in re.findall(r"(-?[\d.]+) (-?[\d.]+)", crate.group(5))
    }

    assert (x, y, width) == (-height / 2, -width / 2, height)
    assert {(-py, px) for px, py in points} | points == points


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"HOPPER_X": 1180.0}, "more than the 6 s cycle"),
        ({"CRATE_LAND": 0.7}, "standing under the conveyor's end"),
        ({"CRATE_CYCLE": 5.0}, "must divide 12 s"),
        ({"G5": (1400.0, 653.0, 92.2)}, "touches gear 5"),
        ({"HINGE": (1280.0, 635.2)}, "runs into the gate"),
        ({"gate_clear": lambda: 1.9}, "isn't shut"),
        ({"LAND_Y": 822.0}, "doesn't fit in a cart"),
    ],
    ids=[
        "too-long-a-ride",
        "lands-as-the-cart-leaves",
        "cycle-breaks-the-loop",
        "through-gear-5",
        "gate-in-the-way",
        "gate-still-open",
        "over-the-shutter",
    ],
)
def test_crates_reject_broken_timing_or_layout(
    crates_part: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    changes: dict[str, object],
    message: str,
) -> None:
    """The generator stops, writing nothing, if the crates can't keep #1392's rules."""
    for name, value in changes.items():
        monkeypatch.setattr(crates_part, name, value)

    with pytest.raises(ValueError, match=message):
        crates_part.crates()


def test_crates_reject_a_crate_cutting_into_the_belt(
    crates_part: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A crate turning round the roller inside its outer face is refused (#1392)."""
    rolls = crates_part.on_roller
    monkeypatch.setattr(
        crates_part, "on_roller", lambda angle: (rolls(angle)[0] - 10, rolls(angle)[1])
    )

    with pytest.raises(ValueError, match="cuts into the belt"):
        crates_part.check_crates()


def test_crates_reject_a_crate_per_turn_other_than_one_per_cart(
    crates_part: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two crates per 6 s would leave every other cart empty (#1392)."""
    monkeypatch.setattr(crates_part, "CRATES", 2)
    monkeypatch.setattr(crates_part, "CRATE_TURN", 3.0)

    with pytest.raises(ValueError, match="one crate must leave the hopper per cart"):
        crates_part.check_crates()


def test_broken_crates_leave_both_pages_untouched(
    generator: ModuleType,
    crates_part: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Write mode reports a broken crate run and leaves both stale pages (#1392)."""
    pages = {}
    for source in PAGES:
        copy = tmp_path / source.name
        stale = source.read_bytes().replace(b'width="829"', b'width="828"', 1)
        copy.write_bytes(stale)
        pages[copy] = stale
    monkeypatch.setattr(crates_part, "CRATE_LAND", 0.7)

    assert generator.main([str(page) for page in pages]) == 2
    assert "standing under the conveyor's end" in capsys.readouterr().err
    for page, stale in pages.items():
        assert page.read_bytes() == stale


@pytest.mark.parametrize(
    ("other", "depth"),
    [
        ([(2, 0), (4, 0), (4, 2), (2, 2)], 0.0),
        ([(1, 0), (3, 0), (3, 2), (1, 2)], 1.0),
        ([(1, 1), (2, 2), (1, 3), (0, 2)], 1.0),
    ],
    ids=["touching", "overlapping", "turned"],
)
def test_overlap_measures_how_deep_two_shapes_cross(
    crates_part: ModuleType, other: list[tuple[float, float]], depth: float
) -> None:
    """Touching shapes don't overlap; crossing ones overlap by their least depth."""
    square = [(0, 0), (2, 0), (2, 2), (0, 2)]

    assert crates_part.overlap(square, other) == pytest.approx(depth)


@pytest.mark.parametrize(
    ("point", "distance"),
    [((1, 1), 0.0), ((5, 1), 3.0), ((5, 6), 5.0)],
    ids=["inside", "beside-an-edge", "past-a-corner"],
)
def test_distance_to_polygon(
    crates_part: ModuleType, point: tuple[float, float], distance: float
) -> None:
    """Distance from a point to a square: 0 inside, else to its edge or corner."""
    square = [(0, 0), (2, 0), (2, 2), (0, 2)]

    assert crates_part.distance_to_polygon(point, square) == pytest.approx(distance)
