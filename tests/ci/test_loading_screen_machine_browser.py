# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_loading_screen_machine_browser.py

"""
The loading-screen machine in the real page (#1383, #1384, #1390): drawn, painted and
moving.

Real DOM, stubbed engine; every animation paused at set times. The oil tear and
the window-size checks are in ``test_loading_screen_tear_browser.py``.
"""

import math

import pytest
from playwright.sync_api import Page, expect

from tests.ci.shell_helpers import (
    BOTH_SHELLS,
    PAINTED,
    centre,
    open_shell,
    seek,
)


@BOTH_SHELLS
def test_loading_machine_renders(shell_page: Page) -> None:
    """
    The gears, pump, conveyor, drive belt, rails, tunnels, shutters and carts are drawn,
    painted and fit in a 1280 x 720 window (#1383, #1384, #1390).
    """
    open_shell(shell_page)
    gears = shell_page.locator("#loading svg").nth(1)

    assert gears.get_attribute("width") == "829"
    for part in (
        ".pump",
        ".pump-pin",
        ".pump-rod",
        ".pump-head",
        ".pump-spring",
        ".pump-needle",
        ".conveyor",
        ".conveyor-roller.left",
        ".conveyor-roller.right",
        ".belt-marks",
        ".drive",
        ".drive-pulley",
        ".drive-marks",
        ".rail",
        ".tunnel-inside",
        ".tunnels",
        ".shutter.left",
        ".shutter.right",
        ".cart.c1",
        ".cart.c2",
        ".cart-wheel",
    ):
        box = shell_page.locator(part).first.bounding_box()
        assert box and box["width"] > 0 and box["height"] > 0, part
        # A box alone passes for a part that is there but not seen (Sourcery, #1393).
        assert shell_page.locator(part).first.evaluate(
            PAINTED
        ), f"{part} is not painted"
    box = gears.bounding_box()
    assert box and box["x"] >= 0 and box["x"] + box["width"] <= 1280
    assert box["y"] + box["height"] <= 720


@BOTH_SHELLS
def test_pump_moves_with_gear_1(shell_page: Page) -> None:
    """
    The crank pin turns counter-clockwise with gear 1, 6 s per turn, and drives the
    piston.
    """
    open_shell(shell_page)
    seek(shell_page, 0)
    gear = centre(shell_page, ".g1")
    pin_0, head_0 = centre(shell_page, ".pump-pin"), centre(shell_page, ".pump-head")
    seek(shell_page, 0.25)
    pin_1 = centre(shell_page, ".pump-pin")
    seek(shell_page, 1.5)
    head_2 = centre(shell_page, ".pump-head")

    def angle(point: tuple[float, float]) -> float:
        """
        Angle of a point around gear 1's centre, in screen coordinates.

        Args:
            point: A point on the page, in CSS pixels.

        Returns:
            float: The angle in radians; y points down, so it falls when the point
            turns counter-clockwise on screen.
        """
        return math.atan2(point[1] - gear[1], point[0] - gear[0])

    turned = (angle(pin_1) - angle(pin_0) + math.pi) % (2 * math.pi) - math.pi
    # y points down, so counter-clockwise on screen is a falling angle: 0.25 s of 6 s is
    # -15 degrees
    assert math.degrees(turned) == pytest.approx(-15, abs=3)
    assert abs(head_2[0] - head_0[0]) > 5, "the piston did not move"


@BOTH_SHELLS
def test_pump_spring_and_gauge_follow_piston(shell_page: Page) -> None:
    """At opposite ends of the stroke the spring and pressure move together."""
    open_shell(shell_page)

    def read_stroke(seconds: float) -> tuple[float, float, float]:
        """
        Piston, spring and gauge at one moment of the gear turn.

        Args:
            seconds: Time into the gear's turn to pause every animation at.

        Returns:
            tuple[float, float, float]: Piston head x (CSS px), spring x scale,
            and gauge needle angle in degrees.
        """
        seek(shell_page, seconds)
        return tuple(shell_page.evaluate("""() => {
                    const transform = selector => new DOMMatrixReadOnly(
                        getComputedStyle(document.querySelector(selector)).transform
                    );
                    const gauge = transform(".pump-needle");
                    return [
                        transform(".pump-head").e,
                        transform(".pump-spring").a,
                        Math.atan2(gauge.b, gauge.a) * 180 / Math.PI
                    ];
                }"""))

    # Use the generated frames closest to the left and right dead centers.
    compressed_x, compressed_scale, high_pressure = read_stroke(0.375)
    extended_x, extended_scale, low_pressure = read_stroke(3.375)

    assert compressed_x < extended_x
    assert 0 < compressed_scale < extended_scale
    assert extended_scale == pytest.approx(1, abs=0.01)
    assert high_pressure == pytest.approx(60, abs=1)
    assert low_pressure == pytest.approx(-60, abs=1)


@BOTH_SHELLS
def test_pump_steam_appears_late_and_clears_for_next_turn(shell_page: Page) -> None:
    """The two puffs peak at staggered times and the first clears for the next turn."""
    open_shell(shell_page)
    first = shell_page.locator(".pump-puff:not(.late)")
    second = shell_page.locator(".pump-puff.late")

    seek(shell_page, 3.37)
    assert float(first.evaluate("(puff) => getComputedStyle(puff).opacity")) < 0.2
    expect(second).to_have_css("opacity", "0.9")

    seek(shell_page, 3.72)
    expect(first).to_have_css("opacity", "0.9")

    # Just before the turn ends: at exactly 6 s the next turn's 0% stop already shows 0.
    seek(shell_page, 5.99)
    assert float(first.evaluate("(puff) => getComputedStyle(puff).opacity")) < 0.01


@BOTH_SHELLS
def test_pump_steam_cloud_follows_the_stroke(shell_page: Page) -> None:
    """
    Each stroke puts out a cloud of six puffs, and it clears before the next one
    (#1385).
    """
    open_shell(shell_page)
    puffs = shell_page.locator(".pump-puff, .pump-steam")
    expect(puffs).to_have_count(6)

    def opacities(seconds: float) -> list[float]:
        """Read each puff's opacity at a moment of the turn."""
        seek(shell_page, seconds)
        return puffs.evaluate_all(
            "puffs => puffs.map(puff => Number(getComputedStyle(puff).opacity))"
        )

    assert max(opacities(1.0)) == 0
    cloud = opacities(3.0)
    assert sum(opacity > 0.3 for opacity in cloud) >= 4
    assert max(opacities(5.99)) < 0.01
    assert opacities(9.0) == pytest.approx(cloud, abs=0.001)


def _turn_and_offsets(page: Page, seconds: float) -> dict[str, float]:
    """
    Angles of the turning parts and offsets of the belt marks at one moment.

    Args:
        page: The open shell page.
        seconds: Time into the gear's turn to pause every animation at.

    Returns:
        dict[str, float]: Screen angles in degrees (y points down, so a rising
        angle is clockwise on screen) and ``stroke-dashoffset`` in px.
    """
    seek(page, seconds)
    return page.evaluate("""() => {
            const angle = selector => {
                const m = new DOMMatrixReadOnly(
                    getComputedStyle(document.querySelector(selector)).transform
                );
                return Math.atan2(m.b, m.a) * 180 / Math.PI;
            };
            // Gear 5 is drawn in a y-flipped group: follow its x axis on screen.
            const gear = document.querySelector(".g5").getScreenCTM();
            const offset = selector => parseFloat(
                getComputedStyle(document.querySelector(selector)).strokeDashoffset
            );
            return {
                gear5: Math.atan2(gear.b, gear.a) * 180 / Math.PI,
                left: angle(".conveyor-roller.left"),
                right: angle(".conveyor-roller.right"),
                pulley: angle(".drive-pulley"),
                belt: offset(".belt-marks"),
                drive: offset(".drive-marks"),
            };
        }""")


def _turned(before: float, after: float) -> float:
    """Signed turn between two angles in degrees, in -180..180."""
    return (after - before + 180) % 360 - 180


@BOTH_SHELLS
def test_conveyor_is_driven_by_gear_5(shell_page: Page) -> None:
    """
    Gear 5's pulley turns with gear 5; the crossed belt turns the rollers the other way
    (#1384).
    """
    open_shell(shell_page)
    start = _turn_and_offsets(shell_page, 0)
    later = _turn_and_offsets(shell_page, 0.25)

    # 0.25 s of a 6 s turn: gear 5 and its pulley -15 degrees (counter-clockwise),
    # the rollers 3 times as far the other way, +45 degrees (clockwise).
    assert _turned(start["gear5"], later["gear5"]) == pytest.approx(-15, abs=1)
    assert _turned(start["pulley"], later["pulley"]) == pytest.approx(-15, abs=1)
    assert _turned(start["left"], later["left"]) == pytest.approx(45, abs=1)
    assert _turned(start["right"], later["right"]) == pytest.approx(45, abs=1)


@BOTH_SHELLS
def test_belt_marks_move_with_the_belts(shell_page: Page) -> None:
    """
    The conveyor's top marks move right at gear 5's tip speed; the drive marks at the
    pulleys' (#1384).
    """
    open_shell(shell_page)
    start = _turn_and_offsets(shell_page, 0)
    later = _turn_and_offsets(shell_page, 0.5)
    top = shell_page.evaluate("""() => {
            const path = document.querySelector(".belt-marks");
            const a = path.getPointAtLength(0), b = path.getPointAtLength(10);
            return [b.x - a.x, b.y - a.y];
        }""")

    # A falling dash offset moves the marks forward along the path, which runs
    # right along the conveyor's top.
    assert top[0] == pytest.approx(10, abs=0.01) and top[1] == pytest.approx(
        0, abs=0.01
    )
    belt_speed = (start["belt"] - later["belt"]) / 0.5
    drive_speed = (start["drive"] - later["drive"]) / 0.5
    assert belt_speed == pytest.approx(2 * math.pi * 92.2 / 6, abs=0.5)
    assert drive_speed == pytest.approx(2 * math.pi * 45 / 6, abs=0.5)


@BOTH_SHELLS
def test_conveyor_motion_is_continuous_across_a_gear_turn(shell_page: Page) -> None:
    """Neither the wheels nor the visible dash phases jump when the clock wraps."""
    open_shell(shell_page)
    before = _turn_and_offsets(shell_page, 5.999)
    after = _turn_and_offsets(shell_page, 6.001)

    # The fastest wheel moves 180°/s, so it turns only 0.36° across this window.
    for wheel in ("pulley", "left", "right"):
        assert abs(_turned(before[wheel], after[wheel])) < 0.5, wheel

    for belt in ("belt", "drive"):
        dash_pair = shell_page.locator(f".{belt}-marks").evaluate("""path =>
            getComputedStyle(path).strokeDasharray.split(",").map(parseFloat)
                .reduce((total, length) => total + length, 0)
        """)
        # The offset resets by whole dash pairs. Compare the visible phase
        # allowing for less than 0.2 SVG units of travel in 2 ms.
        phase_change = math.remainder(after[belt] - before[belt], dash_pair)
        assert abs(phase_change) < 0.25, belt


# ---------------------------------------------------------------- carts and tunnels

RAILWAY = """() => {
    // The railway in the gears <svg>'s units, read from the drawn page: each
    // cart's centre on the rails, how far each shutter is pulled up, each
    // arch's opening and outer edges, the rails' ends and the conveyor's end.
    const gears = document.querySelectorAll("#loading > svg")[1];
    const toView = (element, x, y) => new DOMPoint(x, y).matrixTransform(
        gears.getScreenCTM().inverse().multiply(element.getScreenCTM())
    );
    const box = selector => document.querySelector(selector).getBBox();
    const insides = [...document.querySelectorAll(".tunnel-inside")]
        .map(p => p.getBBox());
    const rings = [...document.querySelectorAll(".tunnels > path")]
        .filter(p => p.getAttribute("fill") === "#000")
        .filter(p => p.getAttribute("d").includes(" H"))
        .map(p => p.getBBox());
    const lift = side => {
        const panel = document.querySelector(`.shutter.${side} > rect`);
        const top = panel.y.baseVal.value;
        const pulled = top - toView(panel, 0, top).y;
        return Math.round(pulled * 100) / 100;  // 0 when down, not 1e-13
    };
    const belt = [...document.querySelectorAll(".conveyor > path")]
        .find(p => !p.getAttribute("class") && p.getAttribute("d").endsWith("Z"));
    const rail = box(".rail");
    return {
        carts: [...document.querySelectorAll(".cart")].map(cart => {
            const origin = toView(cart, 0, 0);
            return [origin.x, origin.y];
        }),
        cartHalf: box(".cart.c1").width / 2,
        lift: { left: lift("left"), right: lift("right") },
        height: box(".shutter.left > rect").height,
        arches: insides.map((inside, k) => ({
            opening: [inside.x, inside.x + inside.width],
            outer: [rings[k].x, rings[k].x + rings[k].width],
        })),
        rail: [rail.x, rail.x + rail.width, rail.y],
        end: belt.getBBox().x + belt.getBBox().width
            + parseFloat(belt.getAttribute("stroke-width")) / 2,
    };
}"""
"""The railway's moving parts and layout at the paused moment (#1390)."""


def _railway(page: Page, seconds: float) -> dict:
    """
    The railway at one moment.

    Args:
        page: The open shell page.
        seconds: Time on the page's clock to pause every animation at.

    Returns:
        dict: What ``RAILWAY`` reads.
    """
    seek(page, seconds)
    return page.evaluate(RAILWAY)


@BOTH_SHELLS
def test_carts_roll_right_and_go_back_unseen(shell_page: Page) -> None:
    """
    Each cart moves right or stands; it goes back to the left tunnel once a loop, with
    both shutters down (#1390).
    """
    open_shell(shell_page)
    times = [k * 0.05 for k in range(81)]
    states = [_railway(shell_page, t) for t in times]
    left, right = (
        (arch["opening"][0] + arch["opening"][1]) / 2 for arch in states[0]["arches"]
    )

    for number in (0, 1):
        jumps = 0
        for t, before, after in zip(times[1:], states, states[1:]):
            x0, x1 = before["carts"][number][0], after["carts"][number][0]
            if x1 < x0 - 0.01:
                jumps += 1
                assert (x0, x1) == pytest.approx((right, left), abs=0.01)
                for state in (before, after):
                    assert state["lift"] == {
                        "left": 0,
                        "right": 0,
                    }, f"jump by {t:.2f} s"
        assert jumps == 1, f"cart {number + 1} went back {jumps} times in 4 s"


@BOTH_SHELLS
def test_a_cart_stops_under_the_conveyors_end_every_2_s(shell_page: Page) -> None:
    """
    At 0, 0.5, 2, 2.5 and 4 s one cart stands under the conveyor's end; at 1.2 and 3.2 s
    none does (#1390).
    """
    open_shell(shell_page)

    def at_end(seconds: float) -> list[int]:
        """Which carts (1, 2) stand under the conveyor's end."""
        state = _railway(shell_page, seconds)
        return [
            number
            for number, (x, _) in enumerate(state["carts"], start=1)
            if x == pytest.approx(state["end"], abs=0.05)
        ]

    assert at_end(0) == at_end(0.5) == at_end(4) == [1]
    assert at_end(2) == at_end(2.5) == [2]
    assert at_end(1.2) == at_end(3.2) == []


@BOTH_SHELLS
def test_shutters_are_up_while_a_cart_crosses_their_arch(shell_page: Page) -> None:
    """
    A shutter is fully up whenever a cart is part in, part out of its arch; down while a
    cart waits inside (#1390).
    """
    open_shell(shell_page)
    crossed = {"left": 0, "right": 0}
    hidden = {"left": 0, "right": 0}
    for step in range(200):
        state = _railway(shell_page, step * 0.02)
        half = state["cartHalf"]
        for side, arch in zip(("left", "right"), state["arches"]):
            for x, _ in state["carts"]:
                touches = x + half > arch["outer"][0] and x - half < arch["outer"][1]
                inside = (
                    arch["opening"][0] <= x - half and x + half <= arch["opening"][1]
                )
                if touches and not inside:
                    crossed[side] += 1
                    assert state["lift"][side] == pytest.approx(
                        state["height"], abs=0.01
                    ), f"{side} shutter not up at {step * 0.02:.2f} s"
                if inside and state["lift"][side] == 0:
                    hidden[side] += 1

    assert all(crossed.values()) and all(hidden.values()), (crossed, hidden)


@BOTH_SHELLS
def test_no_cart_is_seen_outside_the_rails_between_the_arches(shell_page: Page) -> None:
    """
    Every cart stands on the rails, between the left arch's opening and the right one's
    (#1390).
    """
    open_shell(shell_page)
    for step in range(40):
        state = _railway(shell_page, step * 0.1)
        rail_left, rail_right, rail_top = state["rail"]
        (left_opening, _), (_, right_opening) = (
            arch["opening"] for arch in state["arches"]
        )
        for x, y in state["carts"]:
            assert y == pytest.approx(rail_top, abs=0.01), "on the rails"
            assert left_opening <= x - state["cartHalf"]
            assert x + state["cartHalf"] <= right_opening
            assert (
                rail_left < x - state["cartHalf"] < x + state["cartHalf"] < rail_right
            )
