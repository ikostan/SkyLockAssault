# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_loading_screen_spit_browser.py

"""
Godot's jaw and the crates he spits into the hopper, in the real page (#1386).

Real DOM, stubbed engine; every animation paused at set times. Boxes are in CSS
pixels in a 1280 x 720 window.
"""

import pytest
from playwright.sync_api import Page

from tests.ci.shell_helpers import BOTH_SHELLS, PAINTED, open_shell, seek

TEAR_ON_JAW = """() => {
    // Whether any point of the drop's outline is on the jaw's black shape.
    const jaw = document.querySelector(".godot-jaw");
    const drop = document.querySelector(".tear-drop > path");
    const toJaw = jaw.getScreenCTM().inverse().multiply(drop.getScreenCTM());
    const length = drop.getTotalLength();
    for (let i = 0; i < 60; i++) {
        const point = drop.getPointAtLength(length * i / 60);
        const onJaw = new DOMPoint(point.x, point.y).matrixTransform(toJaw);
        if (jaw.isPointInFill(onJaw)) return true;
    }
    return false;
}"""
"""Whether the oil tear touches the jaw at the paused moment."""

BOXES = """() => {
    const box = element => {
        const b = element.getBoundingClientRect();
        return [b.left, b.top, b.right, b.bottom];
    };
    return {
        crates: [...document.querySelectorAll(".spat-crate")].map(box),
        tear: box(document.querySelector(".tear-drop > path")),
        bin: box(document.querySelector(".hopper-bin")),
    };
}"""
"""The spat crates', the tear's and the hopper bin's boxes, in CSS pixels."""

Box = list[float]


def _jaw_drop(page: Page, seconds: float) -> float:
    """
    How far the jaw has dropped at one moment, in the logo's units.

    Args:
        page: The open shell page.
        seconds: Time on the page's clock.

    Returns:
        float: 0 when it is shut.
    """
    seek(page, seconds)
    return page.locator(".godot-jaw").evaluate(
        "jaw => new DOMMatrix(getComputedStyle(jaw).transform).f"
    )


def _boxes(page: Page, seconds: float) -> dict:
    """
    What ``BOXES`` reads at one moment.

    Args:
        page: The open shell page.
        seconds: Time on the page's clock.

    Returns:
        dict: The boxes.
    """
    seek(page, seconds)
    return page.evaluate(BOXES)


def _inside(inner: Box, outer: Box) -> bool:
    """Whether a box is fully inside another."""
    return (
        outer[0] <= inner[0]
        and outer[1] <= inner[1]
        and inner[2] <= outer[2]
        and inner[3] <= outer[3]
    )


def _apart(a: Box, b: Box) -> bool:
    """Whether two boxes don't overlap."""
    return a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]


@BOTH_SHELLS
def test_the_jaw_opens_once_per_gear_turn(shell_page: Page) -> None:
    """Open at 1.3 s, shut at 0.5 s and 2.5 s, and the same a gear turn later."""
    open_shell(shell_page)

    for turn in (0, 6):
        assert _jaw_drop(shell_page, turn + 0.5) == pytest.approx(0)
        assert _jaw_drop(shell_page, turn + 1.3) == pytest.approx(20)
        assert _jaw_drop(shell_page, turn + 2.5) == pytest.approx(0)


@BOTH_SHELLS
def test_a_crate_flies_from_the_mouth_into_the_hopper(shell_page: Page) -> None:
    """
    Near the mouth at 1.05 s, between the head and the hopper at 1.5 s, hidden behind
    the hopper's front from 2.0 s until the next spit.
    """
    open_shell(shell_page)
    first = shell_page.locator(".spat-crate.c1")
    logo = shell_page.locator("#loading svg").first
    head = logo.locator(":scope > path").last.bounding_box()
    jaw = shell_page.locator(".godot-jaw").bounding_box()
    assert head and jaw
    middle = jaw["x"] + jaw["width"] / 2

    left, top, right, bottom = _boxes(shell_page, 1.05)["crates"][0]
    assert first.evaluate(PAINTED)
    assert abs((left + right) / 2 - middle) < 25
    assert abs((top + bottom) / 2 - jaw["y"]) < 25

    state = _boxes(shell_page, 1.5)
    left, top, right, bottom = state["crates"][0]
    assert first.evaluate(PAINTED)
    assert head["x"] + head["width"] < left and right < state["bin"][0]
    assert bottom < state["bin"][1]

    for seconds in (2.0, 3.0, 5.0, 7.0):
        state = _boxes(shell_page, seconds)
        assert _inside(state["crates"][0], state["bin"]), f"seen at {seconds} s"


@BOTH_SHELLS
def test_all_three_crates_wait_in_the_hopper_between_spits(shell_page: Page) -> None:
    """Hidden when the page opens, and from the last landing to the next spit."""
    open_shell(shell_page)
    for seconds in (0, 0.5, 1.0, 2.36, 4.0, 6.0, 7.0, 8.36, 11.9):
        state = _boxes(shell_page, seconds)
        assert len(state["crates"]) == 3
        for crate in state["crates"]:
            assert _inside(crate, state["bin"]), f"seen at {seconds} s"


@BOTH_SHELLS
def test_the_hoppers_front_covers_a_landed_crate(shell_page: Page) -> None:
    """The hopper is drawn over the crates: what shows at a landed crate is the bin."""
    open_shell(shell_page)
    left, top, right, bottom = _boxes(shell_page, 3.0)["crates"][0]

    seen = shell_page.evaluate(
        """([x, y]) => {
            // The GPU warning or the canvas must not answer for the machine.
            const hit = document.elementsFromPoint(x, y)
                .find(e => e.closest(".machine"));
            return hit && !!hit.closest(".hopper");
        }""",
        [(left + right) / 2, (top + bottom) / 2],
    )
    assert seen


@BOTH_SHELLS
def test_crates_pass_clear_of_the_tear_and_the_logos_text(shell_page: Page) -> None:
    """Every 0.02 s of a spit, no crate touches the tear or a letter."""
    open_shell(shell_page)
    letters = shell_page.locator("#loading svg").first.evaluate("""logo => {
        const paths = [...logo.querySelectorAll("path")];
        const head = paths.findIndex(p => p.getAttribute("transform")
            ?.startsWith("scale(.9374"));
        return paths.slice(0, head).map(p => {
            const b = p.getBoundingClientRect();
            return [b.left, b.top, b.right, b.bottom];
        });
    }""")
    assert len(letters) > 10, "GODOT and Game engine"

    for step in range(68):
        seconds = 1.02 + step * 0.02
        state = _boxes(shell_page, seconds)
        for number, crate in enumerate(state["crates"], start=1):
            assert _apart(
                crate, state["tear"]
            ), f"crate {number} on the tear at {seconds:.2f} s"
            for letter in letters:
                assert _apart(
                    crate, letter
                ), f"crate {number} on the logo's text at {seconds:.2f} s"


@BOTH_SHELLS
def test_the_tear_is_never_on_the_jaw_while_it_moves(shell_page: Page) -> None:
    """Over the 12 s loop, the jaw is shut whenever the tear touches it."""
    open_shell(shell_page)
    moved = touched = 0
    for step in range(600):
        seconds = step * 0.02
        dropped = _jaw_drop(shell_page, seconds) > 0
        on_jaw = shell_page.evaluate(TEAR_ON_JAW)
        moved += dropped
        touched += on_jaw
        assert not (dropped and on_jaw), f"at {seconds:.2f} s"

    assert moved and touched
