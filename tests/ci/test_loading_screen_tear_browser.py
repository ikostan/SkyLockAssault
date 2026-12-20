# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_loading_screen_tear_browser.py

"""
The loading screen's oil tear (#1385) and its fit in short and tall windows (#1397), in
the real page.

Real DOM, stubbed engine; every animation paused at set times.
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

ON_LOGO = """([x, y]) => {
    // Whether the logo paints this page point: each path's fill, tested in the
    // path's own units, so the face's holes (the eyes' grey rings) don't count.
    const logo = document.querySelector("#loading svg");
    return [...logo.querySelectorAll("path")].some(path => {
        const point = new DOMPoint(x, y).matrixTransform(path.getScreenCTM().inverse());
        return path.isPointInFill(point);
    });
}"""
"""Whether a page point is on the Godot logo's black shapes."""


def _drop_tip(page: Page) -> tuple[float, float]:
    """
    Where the oil drop's tip is on the page, in CSS pixels.

    Args:
        page: The open shell page, its animations paused.

    Returns:
        tuple[float, float]: The point on the page where the drop's path starts
        (``M0 -48``), wherever the drop is and however it is scaled.
    """
    return tuple(page.locator(".tear-drop").evaluate("""drop => {
                const tip = new DOMPoint(0, -48).matrixTransform(drop.getScreenCTM());
                return [tip.x, tip.y];
            }"""))


def _drop_point(page: Page) -> tuple[float, float]:
    """
    Where the oil drop is on the page: its own origin, in CSS pixels.

    The drop is drawn round its origin and placed with ``translate()``, so this
    is the point the generator moves (TEAR_EYE, TEAR_DRIP, TEAR_LAND), whatever
    its stretch.

    Args:
        page: The open shell page, its animations paused.

    Returns:
        tuple[float, float]: The point on the page.
    """
    return tuple(
        page.locator(".tear-drop").evaluate(
            "drop => { const m = drop.getScreenCTM(); return [m.e, m.f]; }"
        )
    )


def _assert_tear_starts_on_the_right_eye(page: Page) -> None:
    """
    The drop's tip is on the right eye's grey ring at 7 o'clock, and stays still while
    the drop grows.

    Args:
        page: The open shell page.
    """
    logo = page.locator("#loading svg").first
    drop = page.locator(".tear-drop")
    # Right eye: the logo's right pupil, the last path in its last group.
    pupil_box = logo.locator(":scope > g > path").last.bounding_box()
    assert pupil_box and pupil_box["width"] == pytest.approx(43.7, abs=1)
    eye_x = pupil_box["x"] + pupil_box["width"] / 2
    eye_y = pupil_box["y"] + pupil_box["height"] / 2
    pupil_r = pupil_box["width"] / 2

    seek(page, 0.5)
    x, y = _drop_tip(page)
    assert drop.evaluate(PAINTED)
    # The drop hangs below its tip, on the face.
    assert _drop_point(page)[1] > y
    # On the eye's grey ring: off the pupil and the face, close round the pupil.
    assert pupil_r < math.dist((x, y), (eye_x, eye_y)) < 1.5 * pupil_r
    assert not page.evaluate(ON_LOGO, [x, y]), "on the grey ring"
    # At 7 o'clock round the eye, read like a watch: 12 up, clockwise.
    hours = math.degrees(math.atan2(x - eye_x, eye_y - y)) % 360 / 30
    assert hours == pytest.approx(7, abs=0.5), f"at {hours:.1f} o'clock"

    # The tip doesn't move while the drop grows and waits, before it runs.
    for seconds in (0.1, 0.3, 0.8, 1.15):
        seek(page, seconds)
        assert _drop_tip(page) == pytest.approx(
            (x, y), abs=0.3
        ), f"tip moved at {seconds} s"


@BOTH_SHELLS
def test_oil_tear_follows_the_face_onto_gear_1(shell_page: Page) -> None:
    """
    The drop forms at 7 o'clock on the right eye's ring, drips from the face's edge,
    lands on gear 1, then hides (#1385).
    """
    open_shell(shell_page)
    logo = shell_page.locator("#loading svg").first
    gears = shell_page.locator("#loading svg").nth(1)
    drop = shell_page.locator(".tear-drop")

    # The tear's points were measured for these sizes: a change must fail here,
    # not make the drop miss the face or the gear.
    assert (logo.get_attribute("width"), logo.get_attribute("height")) == (
        "1024",
        "414",
    )
    assert gears.get_attribute("width") == "829"
    logo_box, gears_box = logo.bounding_box(), gears.bounding_box()
    assert logo_box and gears_box
    assert (logo_box["width"], logo_box["height"]) == pytest.approx(
        (1024, 414), abs=0.5
    )
    assert gears_box["width"] == pytest.approx(829, abs=0.5)

    _assert_tear_starts_on_the_right_eye(shell_page)

    seek(shell_page, 2.7)
    box = drop.bounding_box()
    assert box
    middle = box["x"] + box["width"] / 2
    assert shell_page.evaluate(ON_LOGO, [middle, box["y"] + 3]), "hanging from the face"
    assert not shell_page.evaluate(
        ON_LOGO, [middle, box["y"] + box["height"] + 4]
    ), "at the face's lower edge"

    gear_x, gear_y = centre(shell_page, ".g1")
    # Gear 1's tip radius, 149.3 units, in CSS pixels.
    gear_r = 149.3 * gears_box["width"] / 2860
    seek(shell_page, 3.3)
    x, y = _drop_point(shell_page)
    assert abs(x - gear_x) < gear_r and y < gear_y - gear_r, "falling over gear 1"
    # It speeds up to the end of its fall, so take the moment it lands.
    seek(shell_page, 3.35)
    x, y = _drop_point(shell_page)
    assert math.dist((x, y), (gear_x, gear_y)) < gear_r, "landing on gear 1"

    seek(shell_page, 3.5)
    expect(shell_page.locator(".tear-splash")).to_have_count(5)
    assert all(
        splash.evaluate(PAINTED) for splash in shell_page.locator(".tear-splash").all()
    ), "the splash shows"

    for seconds in (4, 6, 9, 11.99):
        seek(shell_page, seconds)
        for part in (".tear-drop", ".tear-splash"):
            for element in shell_page.locator(part).all():
                assert not element.evaluate(PAINTED), f"{part} seen at {seconds} s"


@BOTH_SHELLS
def test_oil_tear_runs_down_the_cheek_speeding_up(shell_page: Page) -> None:
    """
    Every 0.1 s between 1.2 s and 2.6 s the drop moves further than the 0.1 s before
    (Sourcery, #1397).
    """
    open_shell(shell_page)
    points = []
    for step in range(15):
        seek(shell_page, 1.2 + 0.1 * step)
        points.append(_drop_point(shell_page))
    steps = [math.dist(a, b) for a, b in zip(points, points[1:])]

    assert all(b > a for a, b in zip(steps, steps[1:])), [round(s, 1) for s in steps]


@BOTH_SHELLS
def test_oil_tear_restarts_only_after_two_gear_turns(shell_page: Page) -> None:
    """
    No splash while the drop falls, no tear at 6.5 s, and the same tear again 12 s later
    (#1385).
    """
    open_shell(shell_page)
    splash = shell_page.locator(".tear-splash").all()
    assert len(splash) == 5

    seek(shell_page, 3.34)
    assert not any(droplet.evaluate(PAINTED) for droplet in splash)

    seek(shell_page, 0.5)
    first_tip = _drop_tip(shell_page)
    drop = shell_page.locator(".tear-drop")
    first_box = drop.bounding_box()
    assert first_box and first_box["height"] > 0 and drop.evaluate(PAINTED)

    seek(shell_page, 6.5)
    assert not drop.evaluate(PAINTED)
    assert not any(droplet.evaluate(PAINTED) for droplet in splash)

    seek(shell_page, 12.5)
    second_box = drop.bounding_box()
    assert second_box and drop.evaluate(PAINTED)
    assert second_box["height"] == pytest.approx(first_box["height"], abs=0.1)
    assert _drop_tip(shell_page) == pytest.approx(first_tip, abs=0.1)
    assert not any(droplet.evaluate(PAINTED) for droplet in splash)


@BOTH_SHELLS
@pytest.mark.parametrize("height", [650, 600, 500])
def test_oil_tear_stays_on_the_eye_in_a_short_window(
    shell_page: Page, height: int
) -> None:
    """
    A window shorter than the loading screen doesn't squeeze the logo or cut its top, so
    the tear still starts on the eye (#1385).
    """
    shell_page.set_viewport_size({"width": 1280, "height": height})
    open_shell(shell_page)
    logo_box = shell_page.locator("#loading svg").first.bounding_box()
    gears_box = shell_page.locator("#loading svg").nth(1).bounding_box()

    assert logo_box and gears_box
    assert (logo_box["width"], logo_box["height"]) == pytest.approx(
        (1024, 414), abs=0.5
    ), "the logo was squeezed"
    assert gears_box["width"] == pytest.approx(829, abs=0.5)
    # The page can't be scrolled (overflow: hidden): only the bottom may be cut
    # off, never the top (CodeRabbit, #1397).
    assert logo_box["y"] == pytest.approx(5, abs=0.5), "top at #loading's padding"
    assert gears_box["y"] + gears_box["height"] > height, "the bottom is cut off"
    _assert_tear_starts_on_the_right_eye(shell_page)


LOADING_GAPS = """() => {
    // Space above the logo and below the gears, inside #loading's padding.
    const loading = document.querySelector("#loading");
    const [logo, gears] = loading.querySelectorAll(":scope > svg");
    const box = loading.getBoundingClientRect(), padding = 5;
    return [
        logo.getBoundingClientRect().top - box.top - padding,
        box.bottom - padding - gears.getBoundingClientRect().bottom,
    ];
}"""
"""The free space above and below the loading content, in CSS pixels."""


@BOTH_SHELLS
@pytest.mark.parametrize("height", [1080, 900, 720])
def test_loading_screen_is_centred_when_it_fits(shell_page: Page, height: int) -> None:
    """In a window tall enough for it, the loading content stays centred (#1397)."""
    shell_page.set_viewport_size({"width": 1280, "height": height})
    open_shell(shell_page)

    above, below = shell_page.evaluate(LOADING_GAPS)

    assert above > 0 and below > 0
    assert above == pytest.approx(below, abs=0.5)


@BOTH_SHELLS
def test_loading_screen_recentres_after_resizing_across_fit_boundary(
    shell_page: Page,
) -> None:
    """
    Resized on one page: centred above the fit height, only the bottom cut off below it,
    centred again (#1397).
    """
    height = 900
    shell_page.set_viewport_size({"width": 1280, "height": height})
    open_shell(shell_page)
    above, below = shell_page.evaluate(LOADING_GAPS)
    fit_height = round(height - above - below)

    for gap in (2, 0, -2, 2):
        shell_page.set_viewport_size({"width": 1280, "height": fit_height + gap})
        expected = (gap / 2, gap / 2) if gap >= 0 else (0, gap)
        assert shell_page.evaluate(LOADING_GAPS) == pytest.approx(expected, abs=0.5)
