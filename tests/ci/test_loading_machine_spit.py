# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_loading_machine_spit.py

"""
Checks for Godot's jaw and the crates he spits into the hopper (#1386).

They read the jaw's and the crates' keyframes and the logo back from the written
pages, not the generator's own constants, except where a test names the spit's
module (``spit.py``) to change its settings.
"""

import hashlib
import math
import re
from pathlib import Path
from types import ModuleType
from xml.etree import ElementTree

import pytest

from tests.ci.loading_machine_helpers import (
    PAGES,
    animation_duration,
    keyframe_stops,
    machine_svg,
    marked_block,
    run_generator,
    written_css,
)

JAW_START = "<!-- LOADING-MACHINE:JAW:START -->"
JAW_END = "<!-- LOADING-MACHINE:JAW:END -->"

LOGO_SHA256 = "1f3e5bc7824a58f8aca0bb0887a7fa989d95acfb6d2934f07877160ed5e60800"
"""The logo's ``<svg>`` as it was before #1386, on one line."""

RULES = ("godot-jaw", "spat-across", "spat-rise", "spat-tumble")
"""The spit's ``@keyframes`` rules."""

MOUTH = (-232, -440)
"""The mouth's centre in the gears ``<svg>``'s units, from #1386."""

TEAR_ON_JAW = (2.03, 3.12)
"""Seconds of the 12 s loop with the tear on the jaw, measured on the real page."""

SCENE = 12.0
"""Seconds before the whole scene repeats."""

NUMBER = r"(-?[\d.]+)"

MOVE = re.compile(rf"translate\({NUMBER}px, {NUMBER}px\)")
"""A ``translate()`` at one stop: x and y."""

TUMBLE = re.compile(rf"rotate\({NUMBER}deg\) scale\({NUMBER}\)")
"""A crate's turn and size at one stop."""

EASING = re.compile(rf"cubic-bezier\({NUMBER}, {NUMBER}, {NUMBER}, {NUMBER}\)")
"""A stop's own timing function."""


def _delays() -> list[float]:
    """Each spat crate's ``animation-delay``, in order, from the written CSS."""
    found = re.findall(
        rf"\.spat-crate\.c(\d+) \.anim \{{ animation-delay: {NUMBER}s; \}}",
        written_css(),
    )
    assert [int(n) for n, _ in found] == list(range(1, len(found) + 1)), found
    return [float(seconds) for _, seconds in found]


def _eased(u: float, declarations: str) -> float:
    """
    How far a move has come, by the stop's timing function (linear without one).

    Args:
        u: Share of the time between two stops, 0 to 1.
        declarations: The first stop's declarations.

    Returns:
        float: Share of the way.
    """
    # CSS defines ease-out as this curve.
    declarations = declarations.replace("ease-out", "cubic-bezier(0, 0, 0.58, 1)")
    match = EASING.search(declarations)
    if match is None:
        assert "animation-timing-function" not in declarations, declarations
        return u
    x1, y1, x2, y2 = map(float, match.groups())

    def bezier(p1: float, p2: float, s: float) -> float:
        """Evaluate a cubic Bezier with endpoints 0 and 1 at parameter s."""
        return 3 * p1 * s * (1 - s) ** 2 + 3 * p2 * s**2 * (1 - s) + s**3

    low, high = 0.0, 1.0
    for _ in range(40):
        middle = (low + high) / 2
        if bezier(x1, x2, middle) < u:
            low = middle
        else:
            high = middle
    return bezier(y1, y2, low)


def _value(name: str, pattern: re.Pattern[str], percent: float) -> list[float]:
    """
    The numbers of a written rule at a percentage, as the browser interpolates them.

    Args:
        name: Animation name.
        pattern: Matches the numbers in a stop's declarations.
        percent: 0 to 100.

    Returns:
        list[float]: One number per group of the pattern.
    """
    track = []
    for stops, declarations in keyframe_stops(name):
        match = pattern.search(declarations)
        assert match, f"{name}: {declarations}"
        values = [float(v) for v in match.groups()]
        track += [(stop, values, declarations) for stop in stops]
    for (p0, v0, eased), (p1, v1, _) in zip(track, track[1:]):
        if p0 <= percent <= p1:
            u = _eased((percent - p0) / (p1 - p0), eased)
            return [a + (b - a) * u for a, b in zip(v0, v1)]
    raise AssertionError(f"{percent}% outside {name}")


def _crate(seconds: float, delay: float) -> tuple[float, float, float, float]:
    """
    A spat crate at a time on the page's clock.

    Args:
        seconds: Seconds on the page's clock.
        delay: The crate's ``animation-delay``.

    Returns:
        tuple[float, float, float, float]: Centre x, centre y, degrees and size.
    """
    period = animation_duration("spit")
    percent = 100 * ((seconds - delay) % period) / period
    x, _ = _value("spat-across", MOVE, percent)
    _, y = _value("spat-rise", MOVE, percent)
    degrees, size = _value("spat-tumble", TUMBLE, percent)
    return x, y, degrees, size


def _reach(degrees: float, size: float) -> float:
    """Half the width of a turned crate's box, its outline included."""
    a = math.radians(degrees)
    return 26 * size * (abs(math.cos(a)) + abs(math.sin(a)))


def _bin_box() -> tuple[float, float, float, float]:
    """The hopper's bin above its funnel: left, top, right and bottom."""
    match = re.search(
        rf'class="hopper-bin" d="M{NUMBER} {NUMBER} H{NUMBER} V{NUMBER}', machine_svg()
    )
    assert match, "no hopper bin"
    left, top, right, bottom = map(float, match.groups())
    return left, top, right, bottom


def _jaw_period() -> float:
    """Seconds per spit, from the jaw's own rule."""
    match = re.search(
        r"\.godot-jaw \{ animation: godot-jaw ([\d.]+)s linear infinite; \}",
        written_css(),
    )
    assert match, "no animation for the jaw"
    return float(match.group(1))


# ---------------------------------------------------------------- pages


def test_both_pages_are_up_to_date_with_the_spit() -> None:
    """``--check`` passes and both pages have the same jaw and spat crates."""
    result = run_generator("--check")
    assert result.returncode == 0, result.stderr

    jaws = [
        marked_block(page.read_text(encoding="utf-8"), JAW_START, JAW_END)
        for page in PAGES
    ]
    assert jaws[0] == jaws[1]
    assert jaws[0].count("<path") == 1
    for page in PAGES:
        assert page.read_text(encoding="utf-8").count('class="spat-crate c') == 3


@pytest.mark.parametrize("shell_file", PAGES, ids=lambda p: p.name)
def test_the_logo_only_gains_the_jaws_class(shell_file: Path) -> None:
    """
    Without the markers, the line breaks round them and the jaw's class, the logo is
    byte for byte the one from before #1386.
    """
    page = shell_file.read_text(encoding="utf-8")
    start = page.index('<svg height="414"')
    logo = page[start : page.index("</svg>", start) + len("</svg>")]
    assert logo.count(JAW_START) == logo.count(JAW_END) == 1
    assert logo.count("class=") == 1
    assert '<path class="godot-jaw" d="m295.00412 263.89328' in logo

    for marker in (JAW_START, JAW_END):
        logo = logo.replace(marker, "")
    logo = re.sub(r"\n[ \t]*", "", logo).replace('class="godot-jaw" ', "")

    assert hashlib.sha256(logo.encode("utf-8")).hexdigest() == LOGO_SHA256


@pytest.mark.parametrize("shell_file", PAGES, ids=lambda p: p.name)
def test_jaw_drift_is_detected_and_repaired(shell_file: Path, tmp_path: Path) -> None:
    """A stale jaw alone fails the drift check and can be regenerated."""
    original = shell_file.read_text(encoding="utf-8")
    jaw = marked_block(original, JAW_START, JAW_END)
    stale_jaw = jaw.replace('class="godot-jaw"', 'class="stale-jaw"', 1)
    assert stale_jaw != jaw
    stale = original.replace(jaw, stale_jaw, 1)
    copy = tmp_path / shell_file.name
    copy.write_text(stale, encoding="utf-8")

    check = run_generator("--check", copy)
    assert check.returncode == 1, check.stderr
    assert copy.name in check.stderr
    assert copy.read_text(encoding="utf-8") == stale

    write = run_generator(copy)
    assert write.returncode == 0, write.stderr
    assert copy.read_text(encoding="utf-8") == original


# ---------------------------------------------------------------- clock


@pytest.mark.parametrize("name", RULES)
def test_spit_stops_run_forward_and_move_only_with_transform(name: str) -> None:
    """Stops go from 0% to 100% in order, and only ``transform`` is animated."""
    stops = keyframe_stops(name)
    times = [stop for selectors, _ in stops for stop in selectors]

    assert times == sorted(times) and times[0] == 0 and times[-1] == 100
    for _, declarations in stops:
        properties = set(re.findall(r"([\w-]+):", declarations))
        assert properties - {"animation-timing-function"} == {"transform"}


def test_as_many_crates_go_into_the_hopper_as_come_out() -> None:
    """Crates per spit x spits in 12 s = crates the gate drops in 12 s."""
    period = animation_duration("spit")

    assert period == _jaw_period() == 6
    assert SCENE % period == 0
    assert len(_delays()) * SCENE / period == SCENE / animation_duration("gate")


def test_the_jaw_drops_20_units_and_shuts_on_time() -> None:
    """Shut until 0.95 s, open 1.08-1.7 s, shut again from 1.85 s (#1386)."""
    period = _jaw_period()

    def drop(seconds: float) -> float:
        """Return the jaw's vertical drop at the given time in seconds."""
        return _value("godot-jaw", MOVE, 100 * seconds / period)[1]

    assert [drop(t) for t in (0, 0.5, 0.94)] == pytest.approx([0, 0, 0])
    assert 0 < drop(1.0) < 20
    assert [drop(t) for t in (1.081, 1.3, 1.699)] == pytest.approx([20, 20, 20])
    assert 0 < drop(1.8) < 20
    assert [drop(t) for t in (1.851, 2.5, 6)] == pytest.approx([0, 0, 0])


def test_the_jaw_is_still_while_the_tear_is_on_it() -> None:
    """None of the jaw's moves in 12 s overlaps the tear's time on the jaw."""
    period = _jaw_period()
    moves = [
        stop
        for stops, declarations in keyframe_stops("godot-jaw")
        for stop in stops
        if 0 < stop < 100
    ]
    for spit in range(round(SCENE / period)):
        start = (spit + min(moves) / 100) * period
        end = (spit + max(moves) / 100) * period
        assert end < TEAR_ON_JAW[0] or start > TEAR_ON_JAW[1], (start, end)


# ---------------------------------------------------------------- crates


def test_crates_leave_the_mouth_small_0_2_s_apart() -> None:
    """At 1.02, 1.22 and 1.42 s, from the mouth's centre, at a quarter of the size."""
    delays = _delays()

    assert all(delay < 0 for delay in delays), "a crate would show unanimated"
    left = [delay % 6 for delay in delays]
    assert left == pytest.approx([1.02, 1.22, 1.42])
    for seconds, delay in zip(left, delays):
        assert _crate(seconds + 1e-6, delay) == pytest.approx(
            (*MOUTH, 0, 0.25), abs=0.01
        )


def test_a_crate_flies_one_smooth_arc_and_tumbles_once() -> None:
    """
    Sideways at a steady speed; up slowing down, then down speeding up; full size
    by the top; one whole turn.
    """
    delay = _delays()[0]
    path = [_crate(1.021 + k * 0.01, delay) for k in range(93)]
    xs, ys, turns, sizes = zip(*path)
    steps = [b - a for a, b in zip(xs, xs[1:])]
    falls = [b - a for a, b in zip(ys, ys[1:])]
    top = ys.index(min(ys))

    assert steps == pytest.approx([steps[0]] * len(steps), rel=0.02)
    assert 0 < top < 20 and ys[top] < MOUTH[1]
    assert all(b > a for a, b in zip(falls, falls[1:])), "it is always pulled down"
    assert list(sizes) == sorted(sizes)
    assert sizes[top + 1 :] == pytest.approx([1] * len(sizes[top + 1 :]))
    assert list(turns) == sorted(turns) and turns[-1] == pytest.approx(360, abs=4)


@pytest.mark.parametrize("elapsed", [0.025, 0.075, 0.1, 0.3, 0.6, 0.925])
def test_flight_model_matches_the_written_animation(
    spit_part: ModuleType, elapsed: float
) -> None:
    """The path validator should check the trajectory that the shell renders."""
    delay = _delays()[0]
    leaves = delay % animation_duration("spit")
    *place, size = spit_part.flight_at(elapsed)
    *drawn_place, drawn_size = _crate(leaves + elapsed, delay)
    # CSS rounds the keyframe percentages, rotation and easing controls.
    assert place == pytest.approx(drawn_place, abs=0.08)
    # Size runs from 0.25 to 1, so it needs a much tighter limit.
    assert size == pytest.approx(drawn_size, abs=0.001)


def test_a_crate_goes_in_through_the_hoppers_top() -> None:
    """Once it reaches the lip's height, it is between the hopper's sides."""
    left, top, right, _ = _bin_box()
    entered = 0
    for k in range(931):
        x, y, degrees, size = _crate(1.02 + k / 1000 + 1e-6, _delays()[0])
        reach = _reach(degrees, size)
        if y + reach > top - 6:
            entered += 1
            assert left - 6 < x - reach and x + reach < right + 6, k
    assert entered


def test_a_crate_waits_hidden_behind_the_hoppers_front_until_the_next_spit() -> None:
    """From landing to the next spit, and when the page opens, it doesn't show."""
    left, top, right, bottom = _bin_box()
    for delay in _delays():
        leaves = delay % 6
        for k in range(50):
            seconds = leaves + 0.931 + k * (6 - 0.932) / 49
            x, y, degrees, size = _crate(seconds, delay)
            reach = _reach(degrees, size)
            assert left < x - reach and x + reach < right, seconds
            assert top < y - reach and y + reach < bottom, seconds


def test_a_crate_waits_in_the_hopper_without_animations() -> None:
    """The place drawn in the SVG is where the crate's cycle ends."""
    period = animation_duration("spit")
    x, y, *_ = _crate(period - 1e-6, 0)
    places = re.findall(
        rf'spat-across anim spit" transform="translate\({NUMBER} 0\)"><g'
        rf' class="spat-rise anim spit" transform="translate\(0 {NUMBER}\)"',
        machine_svg(),
    )

    assert len(places) == 3
    for place in places:
        assert tuple(map(float, place)) == pytest.approx((x, y))


def test_spat_crates_are_outlined_and_fly_behind_the_hoppers_front(
    generator: ModuleType,
) -> None:
    """
    Each has a thin grey outline, to show on the black face, and is drawn before the
    hopper and the tear.
    """
    machine = ElementTree.fromstring("\n".join(generator.build_parts()))
    layers = [group.get("class") for group in machine]
    crates = list(machine[layers.index("spit-crates")])

    assert layers.index("spit-crates") < layers.index("hopper")
    assert layers.index("spit-crates") < layers.index("oil-tear")
    for crate in crates:
        outline = list(crate.iter("rect"))[-1]
        assert outline.get("fill") == "none"
        assert (outline.get("stroke"), outline.get("stroke-width")) == ("#3d3d3d", "4")


# ---------------------------------------------------------------- refused settings


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"SPIT_EVERY": 0.0}, "must be above 0"),
        ({"CRATE_TURN": 0.0}, "must be above 0"),
        ({"FLIGHT": 0.002, "RISE_TIME": 0.001}, "too short to check"),
        ({"SPIT_EVERY": 5.0}, "divide the 12 s scene"),
        ({"CRATE_TURN": 2.5}, "whole number of crates"),
        ({"CRATE_TURN": 60.0}, "whole number of crates"),
        ({"JAW_OPEN": 0.9}, "must open, then shut"),
        ({"SPIT_GAP": 0.5}, "while the jaw is open"),
        ({"SPIT_FIRST": 0.5}, "while the jaw is open"),
        ({"FLIGHT": 5.0}, "land before the next spit"),
        ({"RISE_TIME": 0.93}, "land before the next spit"),
        ({"JAW_SHUT": 2.2}, "the tear is on it"),
        ({"TEAR_ON_JAW": (7.0, 7.2)}, "the tear is on it"),
        ({"RISE": 150.0}, "the logo's text"),
        ({"LAND": (1240.0, 515.0)}, "the hopper's side"),
        ({"LAND": (1310.0, 542.0)}, "hidden behind"),
    ],
    ids=[
        "zero-spit-interval",
        "zero-gate-interval",
        "no-flight-to-check",
        "breaks-the-loop",
        "uneven-count",
        "no-crates",
        "jaw-out-of-order",
        "last-crate-too-late",
        "first-crate-too-early",
        "flight-too-long",
        "no-descent",
        "jaw-under-the-tear",
        "second-spit-under-the-tear",
        "through-the-text",
        "through-the-hoppers-side",
        "sticks-out-of-the-hopper",
    ],
)
def test_spit_rejects_broken_settings(
    spit_part: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    changes: dict[str, object],
    message: str,
) -> None:
    """The generator refuses a spit that breaks a rule of #1386."""
    for name, value in changes.items():
        monkeypatch.setattr(spit_part, name, value)

    with pytest.raises(ValueError, match=message):
        spit_part.spit()


def test_landing_requires_room_for_the_outline(
    spit_part: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A landing with room for the crate body alone leaves its stroke visible."""
    _, top, _, _ = _bin_box()
    x, _ = spit_part.LAND
    # The 48-unit body reaches 24 units from its centre; the stroke adds 2.
    monkeypatch.setattr(spit_part, "LAND", (x, top + 27))
    spit_part.check_path()

    monkeypatch.setattr(spit_part, "LAND", (x, top + 25))
    with pytest.raises(ValueError, match="hidden behind the hopper's front"):
        spit_part.check_path()


def test_crates_per_spit_follow_the_spit_interval(
    spit_part: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A spit every 2 s has one crate; every 6 s, three."""
    assert spit_part.crates_per_spit() == 3
    monkeypatch.setattr(spit_part, "SPIT_EVERY", 2.0)
    assert spit_part.crates_per_spit() == 1


def test_a_broken_spit_leaves_both_pages_untouched(
    generator: ModuleType,
    spit_part: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Nothing is written when the spit breaks a rule, even to stale pages."""
    copies = []
    for page in PAGES:
        copy = tmp_path / page.name
        copy.write_bytes(page.read_bytes().replace(b'width="829"', b'width="828"', 1))
        copies.append((copy, copy.read_bytes()))
    monkeypatch.setattr(spit_part, "RISE", 150.0)

    assert generator.main([str(copy) for copy, _ in copies]) == 2
    for copy, before in copies:
        assert copy.read_bytes() == before
