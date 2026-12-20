# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_loading_screen_crates_browser.py

"""
The loading-screen hopper and crates in the real page (#1392): drawn, painted and
moving.

Real DOM, stubbed engine; every animation paused at set times. Positions are read
in the gears ``<svg>``'s units through ``getScreenCTM()``.
"""

import math

import pytest
from playwright.sync_api import Page

from tests.ci.shell_helpers import BOTH_SHELLS, PAINTED, open_shell, seek

CRATES = """() => {
    // The crates, the carts and what they move past, in the gears <svg>'s units,
    // at the paused moment.
    const gears = document.querySelectorAll("#loading > svg")[1];
    const toView = (element, x, y) => new DOMPoint(x, y).matrixTransform(
        gears.getScreenCTM().inverse().multiply(element.getScreenCTM())
    );
    const turn = element => {
        const m = gears.getScreenCTM().inverse().multiply(element.getScreenCTM());
        return Math.atan2(m.b, m.a) * 180 / Math.PI;
    };
    const lift = side => {
        const panel = document.querySelector(`.shutter.${side} > rect`);
        const top = panel.y.baseVal.value;
        return Math.round((top - toView(panel, 0, top).y) * 100) / 100;
    };
    const gate = document.querySelector(".hopper-gate > rect");
    const bin = document.querySelector(".hopper-bin").getBBox();
    const belt = document.querySelector(".belt-marks");
    const top = belt.getPointAtLength(0);
    const black = [...document.querySelectorAll(".conveyor > path")]
        .find(p => !p.getAttribute("class") && p.getAttribute("d").endsWith("Z"));
    const half = parseFloat(black.getAttribute("stroke-width")) / 2;
    const box = black.getBBox();
    const insides = [...document.querySelectorAll(".tunnel-inside")]
        .map(p => p.getBBox());
    return {
        crates: [...document.querySelectorAll(".crate")].map(crate => {
            const centre = toView(crate, 0, 0);
            return [centre.x, centre.y, turn(crate)];
        }),
        carts: [...document.querySelectorAll(".cart")].map(cart => {
            const origin = toView(cart, 0, 0);
            const load = cart.querySelector(".cart-crate");
            return {
                x: origin.x,
                loaded: Number(getComputedStyle(load).opacity),
            };
        }),
        gate: {
            hinge: [gate.x.baseVal.value, gate.y.baseVal.value],
            outlet: gate.width.baseVal.value,
            angle: turn(gate),
        },
        bin: [bin.x, bin.y, bin.x + bin.width, bin.y + bin.height],
        half: document.querySelector(".crate > rect").width.baseVal.value / 2,
        beltTop: top.y - half,
        beltLeft: top.x,
        // The path's box runs round its centre line: the roller's centre is half
        // its height in from its right end; the belt's outer face is half the
        // belt's thickness further out.
        roller: [box.x + box.width - box.height / 2, box.y + box.height / 2],
        outer: box.height / 2 + half,
        end: box.x + box.width + half,
        rightTunnel: [insides[1].x, insides[1].x + insides[1].width],
        lift: { left: lift("left"), right: lift("right") },
    };
}"""
"""The hopper, the crates and the carts at the paused moment (#1392)."""


def _state(page: Page, seconds: float) -> dict:
    """
    The crates and carts at one moment.

    Args:
        page: The open shell page.
        seconds: Time on the page's clock to pause every animation at.

    Returns:
        dict: What ``CRATES`` reads.
    """
    seek(page, seconds)
    return page.evaluate(CRATES)


@BOTH_SHELLS
def test_hopper_and_crates_render(shell_page: Page) -> None:
    """
    The hopper, its stand and gate, three crates and a loaded cart's crate are drawn,
    painted and fit in a 1280 x 720 window (#1392).
    """
    open_shell(shell_page)
    # 0.5 s: crates on the belt, and cart 1 standing loaded under the conveyor's end.
    seek(shell_page, 0.5)
    for part in (
        ".hopper",
        ".hopper-bin",
        ".hopper-gate",
        ".hopper-stand",
        ".crate.c1",
        ".crate.c2",
        ".crate.c3",
        ".cart.c1 .cart-crate",
    ):
        box = shell_page.locator(part).first.bounding_box()
        assert box and box["width"] > 0 and box["height"] > 0, part
        assert shell_page.locator(part).first.evaluate(
            PAINTED
        ), f"{part} is not painted"
        assert 0 <= box["x"] and box["x"] + box["width"] <= 1280, part
        assert 0 <= box["y"] and box["y"] + box["height"] <= 720, part


BELT_SPEED = 2 * math.pi * 92.2 / 6
"""The conveyor belt's speed: gear 5's tip speed, its tip radius 92.2 (#1384)."""


def _marks(state: dict) -> dict[str, float]:
    """
    Where a crate comes out, lands and rides, from one moment's state.

    Args:
        state: ``_state()`` at any moment.

    Returns:
        dict[str, float]: The outlet's centre x, the gate's top y, a crate's half
        side, a riding crate's centre y and the right roller's centre x.
    """
    return {
        "outlet": state["gate"]["hinge"][0] + state["gate"]["outlet"] / 2,
        "gate_y": state["gate"]["hinge"][1],
        "half": state["half"],
        "on_belt": state["beltTop"] - state["half"],
        "roller_x": state["roller"][0],
    }


def _fell_and_rode(
    states: list[dict], times: list[float], number: int
) -> tuple[int, int]:
    """
    Follow one crate from the gate along the belt, checking each step.

    Under the gate it falls straight down while the gate is open; on the belt's
    flat top it moves right at the belt's speed.

    Args:
        states: ``_state()`` at each time.
        times: The times, 0.02 s apart.
        number: 0, 1 or 2: which crate.

    Returns:
        tuple[int, int]: Steps it fell, and steps it rode.
    """
    marks = _marks(states[0])
    fell = rode = 0
    for t, before, after in zip(times[1:], states, states[1:]):
        (x0, y0, _), (x1, y1, _) = before["crates"][number], after["crates"][number]
        if (
            marks["gate_y"] < y1 + marks["half"]
            and y1 < marks["on_belt"] - 0.01
            and x1 < marks["outlet"] + 1
        ):
            fell += 1
            assert (x1, after["gate"]["angle"]) == pytest.approx(
                (marks["outlet"], 90), abs=0.05
            )
            assert y1 >= y0, f"crate {number + 1} rises at {t:.2f} s"
        # On the belt's flat top; past the right roller's top it rolls round it.
        if (
            abs(y0 - marks["on_belt"]) < 0.01
            and abs(y1 - marks["on_belt"]) < 0.01
            and x1 <= marks["roller_x"]
        ):
            rode += 1
            assert (x1 - x0) / 0.02 == pytest.approx(BELT_SPEED, rel=0.02), t
    return fell, rode


@BOTH_SHELLS
def test_a_crate_drops_from_the_gate_and_rides_the_belt_right(shell_page: Page) -> None:
    """
    A crate comes out under the open gate, falls straight down onto the belt, then
    rides it right at the belt's speed (#1392).
    """
    open_shell(shell_page)
    times = [k * 0.02 for k in range(301)]
    states = [_state(shell_page, t) for t in times]

    for number in range(3):
        fell, rode = _fell_and_rode(states, times, number)
        assert fell > 0 and rode > 0, (number + 1, fell, rode)


@BOTH_SHELLS
def test_a_loaded_cart_moves_right_into_the_right_tunnel(shell_page: Page) -> None:
    """
    While a cart carries a crate it stands or moves right, never left, until it is in
    the right tunnel behind its shut shutter (#1392).
    """
    open_shell(shell_page)
    times = [k * 0.02 for k in range(201)]
    states = [_state(shell_page, t) for t in times]
    for number in range(2):
        last = None
        for t, before, after in zip(times[1:], states, states[1:]):
            cart0, cart1 = before["carts"][number], after["carts"][number]
            if cart0["loaded"] and cart1["loaded"]:
                assert (
                    cart1["x"] >= cart0["x"] - 0.01
                ), f"cart {number + 1} at {t:.2f} s"
                last = after
            if cart0["loaded"] and not cart1["loaded"]:
                # It is unloaded unseen: in the right tunnel, its shutter down.
                left, right = before["rightTunnel"]
                assert cart0["x"] == pytest.approx((left + right) / 2, abs=0.01)
                assert before["lift"]["right"] == 0 and after["lift"]["right"] == 0
        assert last is not None, f"cart {number + 1} never carries a crate"


def _before_roller(state: dict, crate: list[float]) -> dict[str, bool]:
    """Check whether a crate is in the hopper, falling or on the flat belt."""
    x, y, _ = crate
    half = state["half"]
    bx0, by0, bx1, _ = state["bin"]
    outlet = state["gate"]["hinge"][0] + state["gate"]["outlet"] / 2
    gate_y, top = state["gate"]["hinge"][1], state["beltTop"]
    rx = state["roller"][0]
    return {
        "hopper": bx0 <= x - half
        and x + half <= bx1
        and by0 <= y - half
        and y + half <= gate_y,
        "falling": abs(x - outlet) < 0.05 and gate_y < y + half <= top + 0.05,
        "belt": abs(y + half - top) < 0.05 and outlet - 0.05 <= x <= rx + 0.05,
    }


def _at_roller_or_cart(state: dict, crate: list[float]) -> dict[str, bool]:
    """Check whether a crate is on the roller or in a standing cart."""
    x, y, _ = crate
    half = state["half"]
    (rx, ry), outer = state["roller"], state["outer"]
    standing = any(abs(cart["x"] - state["end"]) < 0.05 for cart in state["carts"])
    return {
        "roller": x > rx
        and y < ry
        and abs(math.dist((x, y), (rx, ry)) - outer - half) < 0.1,
        "cart": abs(x - rx - outer - half) < 0.1 and y >= ry - 0.05 and standing,
    }


def _where(state: dict, crate: list[float]) -> str:
    """
    Where a crate is at one moment, out of the places it may be seen in.

    Args:
        state: ``_state()`` at that moment.
        crate: The crate's centre x, centre y and turn.

    Returns:
        str: ``hopper`` (inside the bin, out of sight), ``falling`` (under the
        gate, above the belt), ``belt`` (on its flat top), ``roller`` (rolling
        round the right roller, its face on the belt) or ``cart`` (dropping into
        or lying in a cart standing under the conveyor's end).

    Raises:
        AssertionError: It is anywhere else.
    """
    places = {**_before_roller(state, crate), **_at_roller_or_cart(state, crate)}
    for place, here in places.items():
        if here:
            return place
    x, y, _ = crate
    raise AssertionError(f"crate seen at ({x:.1f}, {y:.1f})")


@BOTH_SHELLS
def test_no_crate_is_seen_outside_the_hopper_belt_a_cart_or_a_tunnel(
    shell_page: Page,
) -> None:
    """
    Every 0.02 s over a run, each crate is hidden in the hopper, falls under the
    gate, lies on the belt, rolls round the right roller or drops into a standing
    cart (#1392).
    """
    open_shell(shell_page)
    seen = {"hopper": 0, "falling": 0, "belt": 0, "roller": 0, "cart": 0}
    for step in range(300):
        state = _state(shell_page, step * 0.02)
        for crate in state["crates"]:
            seen[_where(state, crate)] += 1

    assert all(seen.values()), seen
