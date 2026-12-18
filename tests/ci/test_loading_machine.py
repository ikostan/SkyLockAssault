# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_loading_machine.py

"""
Checks for the loading-screen machine generator (#1383, #1384).

``.github/scripts/build_loading_machine.py`` writes the machine into both
web pages between marker pairs. These tests keep the committed pages and the
generator in step, and hold the generator to its rules: keyframe stops within
0-100%, and motion only through the ``transform`` property, never the separate
``rotate`` / ``translate`` / ``scale`` properties (Chrome/Edge 90+). For the
conveyor and its drive belt (#1384) they check the geometry and speeds read back
from the written page, not the generator's own constants.
"""

import importlib.util
import math
import re
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from xml.etree import ElementTree

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = PROJECT_ROOT / ".github" / "scripts" / "build_loading_machine.py"
PAGES = [PROJECT_ROOT / "custom_shell.html", PROJECT_ROOT / "test_shell.html"]
TEST_ONLY = re.compile(r"TEST-ONLY:(START|END)")


@pytest.fixture(scope="module")
def generator() -> ModuleType:
    """Import the generator script as a module."""
    spec = importlib.util.spec_from_file_location("build_loading_machine", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run(*args: str | Path) -> subprocess.CompletedProcess[str]:
    """Run the generator as CI does."""
    return subprocess.run(
        [sys.executable, str(SCRIPT), *map(str, args)],
        capture_output=True,
        text=True,
        check=False,
    )


def _marked_block(page: str, start: str, end: str) -> str:
    """Text between one marker pair."""
    return page.split(start, 1)[1].split(end, 1)[0]


def test_check_passes_on_the_committed_pages() -> None:
    """Both pages are what the generator writes (CI's check)."""
    result = _run("--check")

    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("shell_file", PAGES, ids=lambda p: p.name)
def test_check_fails_on_a_hand_edited_page(shell_file: Path, tmp_path: Path) -> None:
    """A change inside the markers that the generator didn't write fails, naming the page."""
    copy = tmp_path / shell_file.name
    original = shell_file.read_bytes()
    stale = original.replace(b'r="48"', b'r="50"', 1)
    assert stale != original
    copy.write_bytes(stale)

    result = _run("--check", copy)

    assert result.returncode == 1
    assert shell_file.name in result.stderr
    assert copy.read_bytes() == stale, "--check must not write"


def test_check_ignores_changes_outside_the_markers(tmp_path: Path) -> None:
    """The generator owns only the marked blocks."""
    copy = tmp_path / "custom_shell.html"
    copy.write_text(
        PAGES[0]
        .read_text(encoding="utf-8")
        .replace("Performance Warning", "Perf Warning"),
        encoding="utf-8",
    )

    assert _run("--check", copy).returncode == 0


def test_writing_fixes_a_stale_page(tmp_path: Path) -> None:
    """Running the generator on a hand-edited page restores the committed page."""
    copy = tmp_path / "test_shell.html"
    original = PAGES[1].read_text(encoding="utf-8")
    copy.write_text(original.replace('r="48"', 'r="50"', 1), encoding="utf-8")

    assert _run(copy).returncode == 0
    assert copy.read_text(encoding="utf-8") == original


def test_missing_markers_stop_the_generator(tmp_path: Path) -> None:
    """A page without its markers is an error (exit 2), not a silent skip."""
    copy = tmp_path / "custom_shell.html"
    copy.write_text(
        PAGES[0]
        .read_text(encoding="utf-8")
        .replace("LOADING-MACHINE:PARTS:END", "BROKEN"),
        encoding="utf-8",
    )

    result = _run("--check", copy)

    assert result.returncode == 2
    assert "LOADING-MACHINE:PARTS:START" in result.stderr


@pytest.mark.parametrize(
    "broken",
    ["duplicate-start", "extra-end", "swapped"],
)
def test_broken_marker_pairs_stop_the_generator(
    generator: ModuleType, broken: str
) -> None:
    """Each marker must appear exactly once, START before END (CodeRabbit, #1389)."""
    page = PAGES[0].read_text(encoding="utf-8")
    start, end = generator.MARKERS["parts"]
    indent = " " * 12
    page = {
        "duplicate-start": page.replace(start, f"{start}\n{indent}{start}", 1),
        "extra-end": page.replace(end, f"{end}\n{indent}{end}", 1),
        "swapped": page.replace(start, "@@").replace(end, start).replace("@@", end),
    }[broken]

    with pytest.raises(ValueError, match="pair in that order"):
        generator.render(page)


@pytest.mark.parametrize("shell_file", PAGES, ids=lambda p: p.name)
def test_generator_is_idempotent(generator: ModuleType, shell_file: Path) -> None:
    """Rendering a page twice gives the same page."""
    once = generator.render(shell_file.read_text(encoding="utf-8"))

    assert generator.render(once) == once


@pytest.mark.parametrize("shell_file", PAGES, ids=lambda p: p.name)
def test_each_marker_once_and_outside_test_only(
    generator: ModuleType, shell_file: Path
) -> None:
    """Each marker appears once per page, and none sits inside a TEST-ONLY block."""
    lines = shell_file.read_text(encoding="utf-8").splitlines()
    inside = False
    seen: dict[str, int] = {}
    for number, line in enumerate(lines, start=1):
        match = TEST_ONLY.search(line)
        if match:
            inside = match.group(1) == "START"
            continue
        for start, end in generator.MARKERS.values():
            for marker in (start, end):
                if marker in line:
                    seen[marker] = seen.get(marker, 0) + 1
                    assert (
                        not inside
                    ), f"{shell_file.name}:{number}: {marker} inside TEST-ONLY"

    expected = {marker for pair in generator.MARKERS.values() for marker in pair}
    assert seen == dict.fromkeys(expected, 1)


def test_both_pages_get_the_same_machine(generator: ModuleType) -> None:
    """The marked blocks are identical in both pages."""
    player, test = (page.read_text(encoding="utf-8") for page in PAGES)

    for start, end in generator.MARKERS.values():
        assert _marked_block(player, start, end) == _marked_block(test, start, end)


def _machine_css(generator: ModuleType) -> str:
    """The marked CSS block of the player page."""
    start, end = generator.MARKERS["css"]
    return _marked_block(PAGES[0].read_text(encoding="utf-8"), start, end)


def test_keyframe_stops_are_within_0_and_100_percent(generator: ModuleType) -> None:
    """A browser drops stops outside 0-100% without a warning."""
    stops = [
        float(stop)
        for rule in re.findall(r"@keyframes [\w-]+ \{.*", _machine_css(generator))
        for stop in re.findall(r"(-?\d+(?:\.\d+)?)%", rule)
    ]

    assert stops, "no keyframes found"
    assert all(0 <= stop <= 100 for stop in stops), sorted(set(stops))


def test_no_separate_transform_properties(generator: ModuleType) -> None:
    """No separate rotate / translate / scale properties: they need Chrome/Edge 104+."""
    found = generator.SEPARATE.findall(_machine_css(generator))

    assert found == []


def test_gears_svg_has_the_fixed_size(generator: ModuleType) -> None:
    """Gears drawn 1.45x bigger, in an 829 px ``<svg>`` with room for the whole machine (#1382)."""
    tag = generator.build_svg_tag()[0]

    assert 'viewBox="-650 0 2860 960"' in tag
    assert 'width="829"' in tag
    assert 'style="overflow: visible"' in tag


def test_pump_does_one_stroke_per_gear_turn(generator: ModuleType) -> None:
    """The crank pin is back where it started after one gear turn, and the piston moves."""
    start = generator.crank(0)
    end = generator.crank(generator.PERIOD)
    half = generator.crank(generator.PERIOD / 2)

    assert start == pytest.approx(end)
    assert abs(half[2] - start[2]) > 100


def test_check_reports_all_stale_pages_without_writing(tmp_path: Path) -> None:
    """An up to date page between two stale pages does not stop the check."""
    original = PAGES[0].read_bytes()
    stale = original.replace(b'width="829"', b'width="828"', 1)
    assert stale != original
    pages = {
        tmp_path / "stale-player.html": stale,
        tmp_path / "up-to-date.html": original,
        tmp_path / "stale-test.html": stale,
    }
    for path, content in pages.items():
        path.write_bytes(content)

    result = _run("--check", *pages)

    assert result.returncode == 1, result.stderr
    for path, content in pages.items():
        assert (path.name in result.stderr) == (content == stale)
        assert path.read_bytes() == content


def test_write_leaves_page_untouched_when_generated_css_is_invalid(
    generator: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Write mode validates the generated CSS before replacing stale content."""
    path = tmp_path / "shell.html"
    stale = PAGES[0].read_bytes().replace(b'width="829"', b'width="828"', 1)
    path.write_bytes(stale)
    css, svg = generator.pump()
    broken_css = [*css, "@keyframes broken { -1% { transform: none; } }"]
    monkeypatch.setattr(generator, "pump", lambda: (broken_css, svg))

    assert generator.main([str(path)]) == 2
    error = capsys.readouterr().err
    assert path.name in error
    assert "outside 0-100%" in error
    assert path.read_bytes() == stale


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
    generator: ModuleType, seconds: float, pin_offset: tuple[int, int]
) -> None:
    """The pin follows gear 1 counter-clockwise; the rod stays on the piston."""
    gear_x, axis_y = 280.4, 265
    pin_x, pin_y, piston_x = generator.crank(seconds)
    dx, dy = pin_offset

    assert (pin_x, pin_y) == pytest.approx((gear_x + dx, axis_y + dy))
    assert piston_x < pin_x, "the piston must stay on the cylinder side of the pin"
    assert math.hypot(pin_x - piston_x, pin_y - axis_y) == pytest.approx(420)


def test_text_after_a_start_marker_stops_the_generator(tmp_path: Path) -> None:
    """A START that is not the last thing on its line is an error, not "up to date"."""
    copy = tmp_path / "custom_shell.html"
    original = PAGES[0].read_bytes()
    start = b"<!-- LOADING-MACHINE:PARTS:START -->"
    stale = original.replace(start + b"\n", start + b" \n", 1).replace(
        b'r="48"', b'r="50"', 1
    )
    assert stale.count(start + b" \n") == 1 and b'r="50"' in stale
    copy.write_bytes(stale)

    result = _run("--check", copy)

    assert result.returncode == 2
    assert "LOADING-MACHINE:PARTS:START" in result.stderr
    assert copy.read_bytes() == stale, "--check must not write"


def test_a_broken_page_stops_every_write(tmp_path: Path) -> None:
    """A stale page is not written when a later page has broken markers."""
    stale_page = tmp_path / "custom_shell.html"
    broken_page = tmp_path / "test_shell.html"
    stale = PAGES[0].read_bytes().replace(b'r="48"', b'r="50"', 1)
    broken = PAGES[1].read_bytes().replace(b"LOADING-MACHINE:PARTS:END", b"BROKEN")
    assert stale != PAGES[0].read_bytes() and broken != PAGES[1].read_bytes()
    stale_page.write_bytes(stale)
    broken_page.write_bytes(broken)

    result = _run(stale_page, broken_page)

    assert result.returncode == 2
    assert broken_page.name in result.stderr
    assert stale_page.read_bytes() == stale, "nothing is written when a page fails"
    assert broken_page.read_bytes() == broken


GEAR_DURATION = re.compile(
    r"((?:\.g[1-5]\s*,?\s*)+)\{\s*animation-duration:\s*([\d.]+)s\s*;"
)
"""A gear rule that sets ``animation-duration``: its selector list and seconds."""


@pytest.mark.parametrize("shell_file", PAGES, ids=lambda p: p.name)
def test_gears_turn_on_the_generator_clock(
    generator: ModuleType, shell_file: Path
) -> None:
    """The hand-written gear CSS and the generated machine use the same period."""
    durations = {
        gear: float(seconds)
        for selectors, seconds in GEAR_DURATION.findall(
            shell_file.read_text(encoding="utf-8")
        )
        for gear in re.findall(r"\.(g[1-5])", selectors)
    }

    assert sorted(durations) == ["g1", "g2", "g3", "g4", "g5"], durations
    assert set(durations.values()) == {generator.PERIOD}, (
        f"gears turn every {durations} s but the machine runs on "
        f"PERIOD = {generator.PERIOD} s"
    )


@pytest.mark.parametrize(
    ("bad_css", "message"),
    [
        ("@keyframes x { -0.001% { transform: none; } }", "outside 0-100%"),
        ("@keyframes x { 100.001% { transform: none; } }", "outside 0-100%"),
        (
            "@keyframes x { -.5% { opacity: 0; } 100% { opacity: 1; } }",
            "outside 0-100%",
        ),
        (
            "@keyframes x {\n  0% { opacity: 0; }\n  -1% { opacity: 1; }\n}",
            "outside 0-100%",
        ),
        ("@keyframes x { 0%, 120% { opacity: 0; } }", "outside 0-100%"),
        ("@keyframes x { half { opacity: 0; } }", "not a percentage"),
        ("@keyframes x { 55.% { opacity: 0; } }", "not a percentage"),
        ("@keyframes x { \u0665\u0665% { opacity: 0; } }", "not a percentage"),
        ("@keyframes x { 0% { opacity: 0; }", "could not be read"),
        (".x { rotate: 10deg; }", "Chrome/Edge 104+"),
        (".x { translate: 1px 2px; }", "Chrome/Edge 104+"),
        (".x { scale: 2; }", "Chrome/Edge 104+"),
        (".x { ROTATE: 30deg; }", "Chrome/Edge 104+"),
        (".x { Translate: 1px 2px; }", "Chrome/Edge 104+"),
        ("@KEYFRAMES x { 120% { opacity: 0; } }", "outside 0-100%"),
    ],
    ids=[
        "stop-before-0",
        "stop-past-100",
        "leading-dot-negative",
        "multiline",
        "second-in-a-list",
        "not-a-percentage",
        "trailing-decimal-point",
        "non-ascii-digits",
        "unclosed-rule",
        "rotate",
        "translate",
        "scale",
        "rotate-upper-case",
        "translate-mixed-case",
        "keyframes-upper-case",
    ],
)
def test_validator_rejects_broken_css(
    generator: ModuleType, bad_css: str, message: str
) -> None:
    """The generator refuses to write CSS that breaks its rules."""
    with pytest.raises(ValueError, match=message):
        generator.validate_css([bad_css])


def test_validator_accepts_good_css(generator: ModuleType) -> None:
    """Boundary stops, from / to, lists, several lines and % values in declarations pass."""
    generator.validate_css(
        [
            "@keyframes a { 0% { opacity: 0; } 100.000% { opacity: 1; } }",
            "@keyframes b {\n  from { transform: translate(-50%, 0); }\n"
            "  .5%, 55.0% { opacity: 0; }\n  to { transform: none; }\n}",
            "@KEYFRAMES c { FROM { opacity: 0; } To { opacity: 1; } }",
        ]
    )


def _line_with(lines: list[str], marker: str) -> int:
    """
    Index of the one line that holds a marker.

    Args:
        lines: A page's lines.
        marker: The marker to find.

    Returns:
        int: The index of the line that holds ``marker``.
    """
    found = [index for index, text in enumerate(lines) if marker in text]
    assert len(found) == 1, f"{marker} is on {len(found)} lines"
    return found[0]


@pytest.mark.parametrize(
    ("outer", "inner"),
    [("parts", "svg"), ("svg", "parts")],
    ids=["parts-start-moved-up", "svg-end-moved-down"],
)
def test_overlapping_marker_blocks_stop_the_generator(
    generator: ModuleType, outer: str, inner: str
) -> None:
    """A pair inside another pair's block is an error before anything is replaced."""
    page = PAGES[0].read_text(encoding="utf-8")
    inner_start, inner_end = generator.MARKERS[inner]
    outer_start, outer_end = generator.MARKERS[outer]
    lines = page.splitlines(True)
    if page.index(outer_start) > page.index(inner_start):
        # Move the outer START line up, just above the inner START line.
        moved = lines.pop(_line_with(lines, outer_start))
        lines.insert(_line_with(lines, inner_start), moved)
    else:
        # Move the outer END line down, just below the inner END line.
        moved = lines.pop(_line_with(lines, outer_end))
        lines.insert(_line_with(lines, inner_end) + 1, moved)
    page = "".join(lines)
    assert (
        page.index(outer_start)
        < page.index(inner_start)
        < page.index(inner_end)
        < page.index(outer_end)
    )

    with pytest.raises(ValueError, match=r"sits inside the .* block"):
        generator.render(page)


def test_pump_puts_out_a_steam_cloud(generator: ModuleType) -> None:
    """Six puffs rise from the chimney each stroke, staggered within the 6 s turn (#1385)."""
    svg, css = _machine_svg(), _written_css()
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
    chimney_x = generator.CYL_X0 + 73

    assert len(puffs) == 6, puffs
    assert all(abs(float(cx) - chimney_x) <= 15 for _, cx, _, _ in puffs)
    assert len(delays) == 4 and len(set(delays)) == 4
    assert all(-generator.PERIOD < delay < 0 for delay in delays)
    assert (
        ".pump-steam { animation-name: pump-puff;" in css
    ), "they rise like the first two"


# ---------------------------------------------------------------- conveyor

GEAR_5 = (1100.5, 653.0, 92.2)
"""Gear 5's centre and tip radius, measured from its traced path; it turns counter-clockwise."""

PATH_STEP = re.compile(r"([MLAZ])([^MLAZ]*)")
"""One command of the generated path data (absolute M, L, A and Z only)."""


def _machine_svg() -> str:
    """The marked SVG block of the player page."""
    return _marked_block(
        PAGES[0].read_text(encoding="utf-8"),
        "<!-- LOADING-MACHINE:PARTS:START -->",
        "<!-- LOADING-MACHINE:PARTS:END -->",
    )


def _written_css() -> str:
    """The marked CSS block of the player page, read without the generator."""
    return _marked_block(
        PAGES[0].read_text(encoding="utf-8"),
        "/* LOADING-MACHINE:CSS:START */",
        "/* LOADING-MACHINE:CSS:END */",
    )


def _path(css_class: str) -> list[tuple[str, list[float]]]:
    """
    Commands of the path drawn with a class.

    Args:
        css_class: The class the path's marks are drawn with.

    Returns:
        list[tuple[str, list[float]]]: Each command and its numbers.
    """
    match = re.search(rf'<path class="{css_class} anim" d="([^"]+)"', _machine_svg())
    assert match, f"no {css_class} path"
    return [
        (command, [float(n) for n in numbers.split()])
        for command, numbers in PATH_STEP.findall(match.group(1))
    ]


def _path_length(steps: list[tuple[str, list[float]]]) -> float:
    """
    Length of a path made of lines and circular arcs.

    Args:
        steps: Path commands from ``_path``.

    Returns:
        float: The path's length, including the line ``Z`` draws back to the
        start; an arc's angle comes from its chord and flags.
    """
    length, here, start = 0.0, (0.0, 0.0), (0.0, 0.0)
    for command, numbers in steps:
        if command == "M":
            here = start = (numbers[0], numbers[1])
        elif command == "Z":
            length += math.dist(here, start)
            here = start
        elif command == "L":
            length += math.dist(here, numbers)
            here = (numbers[0], numbers[1])
        elif command == "A":
            radius, large, end = numbers[0], numbers[3], numbers[5:7]
            angle = 2 * math.asin(min(1.0, math.dist(here, end) / (2 * radius)))
            length += radius * (2 * math.pi - angle if large else angle)
            here = (end[0], end[1])
    return length


def _keyframe_end(name: str, prop: str) -> float:
    """
    The number a ``@keyframes`` rule ends on (its 100% stop), for one property.

    Args:
        name: Animation name.
        prop: ``stroke-dashoffset`` or ``rotate`` (inside ``transform``).

    Returns:
        float: Pixels for ``stroke-dashoffset``, degrees for ``rotate``.
    """
    rule = re.search(rf"@keyframes {name} \{{(.*)", _written_css())
    assert rule, f"no @keyframes {name}"
    pattern = {
        "stroke-dashoffset": r"100% \{ stroke-dashoffset: (-?[\d.]+)px; \}",
        "rotate": r"100% \{ transform: rotate\((-?[\d.]+)deg\); \}",
    }[prop]
    value = re.search(pattern, rule.group(1))
    assert value, f"{name} has no 100% {prop}"
    return float(value.group(1))


def _dash_pattern(css_class: str) -> float:
    """
    Length of one mark and one gap on a belt.

    Args:
        css_class: The class the belt's marks are drawn with.

    Returns:
        float: The dash plus the gap.
    """
    match = re.search(
        rf'<path class="{css_class} anim" [^>]*stroke-dasharray="([\d.]+) ([\d.]+)"',
        _machine_svg(),
    )
    assert match, f"no dash pattern on {css_class}"
    return float(match.group(1)) + float(match.group(2))


def _turning_centre(css_class: str) -> tuple[float, float]:
    """
    The transform-origin of a turning part, from the written CSS.

    Args:
        css_class: The part's selector without the dot, e.g. ``conveyor-roller.left``.

    Returns:
        tuple[float, float]: The centre it turns about, in viewBox units.
    """
    match = re.search(
        rf"\.{re.escape(css_class)} \{{[^}}]*transform-origin: (-?[\d.]+)px (-?[\d.]+)px;",
        _written_css(),
    )
    assert match, f"no transform-origin for .{css_class}"
    return float(match.group(1)), float(match.group(2))


def test_conveyor_belt_runs_at_gear_5_tip_speed(generator: ModuleType) -> None:
    """The belt's marks move at gear 5's tip speed (2 pi x 92.2 / 6 s), as its teeth rest on it."""
    period = generator.PERIOD
    tip_speed = 2 * math.pi * GEAR_5[2] / period

    belt_speed = -_keyframe_end("belt-run", "stroke-dashoffset") / period

    assert tip_speed == pytest.approx(96.55, abs=0.01)
    assert belt_speed == pytest.approx(tip_speed, abs=0.01)


def test_rollers_turn_three_times_per_gear_turn_at_belt_speed(
    generator: ModuleType,
) -> None:
    """Rollers turn clockwise, 3 times per gear turn, with their rims at the belt's speed."""
    degrees = _keyframe_end("roller-turn", "rotate")
    top = _path("belt-marks")[1][1][1]
    roller_y = _turning_centre("conveyor-roller.left")[1]
    # The belt's centre line runs half the belt's thickness above the roller's rim.
    roller_r = roller_y - top - generator.BELT_T / 2

    rim_speed = math.radians(degrees) * roller_r / generator.PERIOD

    assert degrees == 1080, "positive rotate() is clockwise on screen"
    assert rim_speed == pytest.approx(
        -_keyframe_end("belt-run", "stroke-dashoffset") / generator.PERIOD, abs=0.05
    )


def test_drive_belt_runs_at_the_same_speed_on_both_pulleys(
    generator: ModuleType,
) -> None:
    """Gear 5's pulley (r 45) and the roller's (r 15) move the drive belt at one speed."""
    period = generator.PERIOD
    radii = sorted(
        {numbers[0] for command, numbers in _path("drive-marks") if command == "A"}
    )
    roller_pulley, gear_pulley = radii
    gear_degrees = _keyframe_end("drive-pulley", "rotate")
    roller_degrees = _keyframe_end("roller-turn", "rotate")

    gear_rim = math.radians(abs(gear_degrees)) * gear_pulley / period
    roller_rim = math.radians(roller_degrees) * roller_pulley / period
    belt = -_keyframe_end("drive-run", "stroke-dashoffset") / period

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
    """Each belt is a whole number of mark pairs long, and moves whole pairs per gear turn."""
    steps = _path(css_class)
    pattern = _dash_pattern(css_class)
    pairs_round = _path_length(steps) / pattern
    last = [numbers[-2:] for command, numbers in steps if command in "LA"][-1]

    # The belt closes on itself: Z adds no segment, so no mark is cut short there
    # (Sourcery, #1393). _path_length counts a Z segment anyway.
    assert steps[-1][0] == "Z"
    assert last == pytest.approx(steps[0][1], abs=0.01)
    pairs_per_turn = -_keyframe_end(animation, "stroke-dashoffset") / pattern

    assert pairs_round == pytest.approx(round(pairs_round), abs=0.01)
    assert pairs_per_turn == pytest.approx(round(pairs_per_turn), abs=0.01)


def test_belt_roller_and_pulley_cycles_divide_12_s(generator: ModuleType) -> None:
    """Every new part repeats a whole number of times in 12 s, so the scene loops."""
    period = generator.PERIOD
    cycles = {
        "belt marks": period
        * _dash_pattern("belt-marks")
        / -_keyframe_end("belt-run", "stroke-dashoffset"),
        "drive marks": period
        * _dash_pattern("drive-marks")
        / -_keyframe_end("drive-run", "stroke-dashoffset"),
        "rollers": period * 360 / _keyframe_end("roller-turn", "rotate"),
        "gear 5 pulley": period * 360 / abs(_keyframe_end("drive-pulley", "rotate")),
    }

    for part, seconds in cycles.items():
        repeats = 12 / seconds
        assert repeats == pytest.approx(
            round(repeats), abs=1e-3
        ), f"{part}: {seconds} s"


def test_drive_belt_is_crossed_and_tangent_to_both_pulleys() -> None:
    """Both runs are internal tangents that cross, and the belt runs the way the pulleys turn."""
    # M p1, L q1, A (round the roller to q2), L p2, A (round gear 5 back to p1), Z
    (_, p1), (_, q1), (_, roller_arc), (_, p2), (_, gear_arc), _ = _path("drive-marks")
    q2 = roller_arc[5:7]
    gear = GEAR_5[:2]
    roller = _turning_centre("conveyor-roller.left")

    def unit(start: Sequence[float], end: Sequence[float]) -> tuple[float, float]:
        """Unit vector from start to end."""
        length = math.dist(start, end)
        return (end[0] - start[0]) / length, (end[1] - start[1]) / length

    def dot(u: Sequence[float], v: Sequence[float]) -> float:
        """Dot product of two 2D vectors."""
        return u[0] * v[0] + u[1] * v[1]

    # The belt runs p1 -> q1 and q2 -> p2; p1 and p2 touch gear 5's pulley, q1 and q2 the roller's.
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


def test_gear_5_rests_on_the_belt_between_the_rollers(generator: ModuleType) -> None:
    """The belt's top face is level with gear 5's bottom tip, and its top runs right."""
    (_, start), (_, end), *_ = _path("belt-marks")
    left, right = (
        _turning_centre("conveyor-roller.left"),
        _turning_centre("conveyor-roller.right"),
    )

    assert start[1] == end[1], "the top run is level"
    assert start[1] - generator.BELT_T / 2 == pytest.approx(sum(GEAR_5[1:]), abs=0.01)
    assert end[0] > start[0], "the path, and so its marks, runs right along the top"
    assert (start[0], end[0]) == pytest.approx((left[0], right[0]), abs=0.01)
    assert left[0] + 30 < GEAR_5[0] < right[0], "gear 5 sits over the belt"
    assert left[1] == right[1]


def test_conveyor_stands_on_the_ground_inside_the_view(generator: ModuleType) -> None:
    """Legs and base end on the ground line, inside the gears' viewBox."""
    svg = _machine_svg().split('<g class="conveyor">', 1)[1]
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

    assert feet == [generator.GROUND - 7] * 2, "feet sit in the base"
    assert y + 14 == generator.GROUND
    assert left <= x and x + width <= left + view_width
    assert generator.GROUND <= top + view_height


@pytest.mark.parametrize(
    ("distance", "expected_length"),
    [(60.0, 120 * math.pi), (120.0, 80 * math.pi + 120 * math.sqrt(3))],
    ids=["touching-pulleys", "separate-pulleys"],
)
def test_crossed_belt_length(
    generator: ModuleType, distance: float, expected_length: float
) -> None:
    """At contact the tangents vanish; at twice that spacing the wrap is 240°."""
    assert generator.crossed_belt_length(distance) == pytest.approx(expected_length)


def test_left_roller_rejects_an_unreachable_mark_count(
    generator: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A shorter belt cannot reach between the axles at their fixed heights."""
    monkeypatch.setattr(generator, "X_LEFT_NOMINAL", generator.G5[0])
    minimum_length = generator.crossed_belt_length(generator.ROLLER_Y - generator.G5[1])
    # The nearest count is eight, but eight pairs are shorter than the minimum.
    monkeypatch.setattr(generator, "DRIVE_PATTERN", minimum_length / 8.2)

    with pytest.raises(ValueError, match="whole mark pairs left of gear 5"):
        generator.place_left_roller()


@pytest.mark.parametrize(
    ("nominal", "expected_x"),
    [(1706.0, 1688.53), (1707.0, 1724.74)],
    ids=["round-down", "round-up"],
)
def test_right_roller_uses_the_nearest_seamless_position(
    generator: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    nominal: float,
    expected_x: float,
) -> None:
    """Nominals on either side of the midpoint snap to the 21 or 22 pair loop."""
    monkeypatch.setattr(generator, "X_RIGHT_NOMINAL", nominal)

    assert generator.place_right_roller() == pytest.approx(expected_x, abs=0.01)


@pytest.mark.parametrize(
    ("group_class", "mark_class", "layer_count"),
    [("conveyor", "belt-marks anim", 2), ("drive", "drive-marks anim", 3)],
    ids=["conveyor-belt", "drive-belt"],
)
def test_belt_marks_follow_the_painted_belt(
    generator: ModuleType, group_class: str, mark_class: str, layer_count: int
) -> None:
    """The closed belt silhouette and its moving marks share a path and paint in order."""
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


# ---------------------------------------------------------------- oil tear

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
    r"transform: translate\((-?[\d.]+)px, (-?[\d.]+)px\) scale\((-?[\d.]+), (-?[\d.]+)\);"
)
"""The drop's transform at one stop: where it is and how it is stretched."""


def _keyframe_stops(name: str) -> list[tuple[list[float], str]]:
    """
    The stops of a written ``@keyframes`` rule.

    Args:
        name: Animation name.

    Returns:
        list[tuple[list[float], str]]: Each stop's percentages and declarations, in order.
    """
    rule = re.search(rf"@keyframes {name} \{{(.*)", _written_css())
    assert rule, f"no @keyframes {name}"
    body = rule.group(1).split("\n", 1)[0]
    return [
        ([float(stop.strip()[:-1]) for stop in selectors.split(",")], declarations)
        for selectors, declarations in re.findall(r"([\d.%, ]+)\{([^}]*)\}", body)
    ]


def _tear_period() -> float:
    """Seconds per tear, from the written CSS."""
    match = re.search(
        r"\.machine \.anim\.tear \{ animation-duration: ([\d.]+)s; \}", _written_css()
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
    for stops, declarations in _keyframe_stops("tear-drop"):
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
    generator: ModuleType, seconds: float
) -> None:
    """A time in the tear's cycle becomes a stop the browser keeps, at that time to within 1 ms (#1385)."""
    stop = generator.tear_stop(seconds)
    percent = float(stop[:-1])

    assert generator.STOP.fullmatch(stop), f"{stop!r} is not a percentage stop"
    assert 0 <= percent <= 100
    assert percent / 100 * generator.TEAR_PERIOD == pytest.approx(seconds, abs=0.001)


def test_tear_stop_keeps_impact_and_burst_apart(generator: ModuleType) -> None:
    """The landing and the splash's burst, 10 ms apart, get two stops in that order; the cycle runs 0% to 100% (#1385)."""
    impact = float(generator.tear_stop(generator.TEAR_HIT)[:-1])
    burst = float(generator.tear_stop(generator.TEAR_HIT + 0.01)[:-1])

    assert impact < burst, "the two stops must not round into one"
    assert float(generator.tear_stop(0)[:-1]) == 0
    assert float(generator.tear_stop(generator.TEAR_PERIOD)[:-1]) == 100


def test_oil_tear_cycle_divides_12_s(generator: ModuleType) -> None:
    """One tear every 12 s: two gear turns, so the scene still loops every 12 s (#1385)."""
    period = _tear_period()
    tear_parts = re.findall(r'class="(tear-[\w-]+[^"]*)"', _machine_svg())

    assert period == 12
    assert period % generator.PERIOD == 0
    assert len(tear_parts) == 6, tear_parts
    assert all("anim tear" in classes for classes in tear_parts), tear_parts


def test_oil_tear_follows_its_timeline() -> None:
    """Forms on the eye by 0.8 s, waits, hangs at the face's edge at 2.6 s, lands on gear 1 at 3.35 s."""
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
    """While the drop grows, and while it stretches at the face's edge, its tip doesn't move."""
    for seconds in times:
        x, y, _, sy = _drop_at(seconds)
        assert (x, y - TEAR_TIP * sy) == pytest.approx(tip, abs=1e-6), f"{seconds} s"


def test_oil_tear_tip_is_the_drop_path_start(generator: ModuleType) -> None:
    """The tip the keyframes hold still is where the drop's path starts."""
    assert generator.TEAR_DROP.startswith(f"M0 -{TEAR_TIP} ")
    assert generator.TEAR_TIP == TEAR_TIP


def test_oil_tear_stops_are_in_order_and_speed_up() -> None:
    """Stops run forward in time; the fall speeds up (ease-in). The run down the cheek is computed (#1385)."""
    stops = _keyframe_stops("tear-drop")
    times = [stop for selectors, _ in stops for stop in selectors]
    eased = [
        selectors[0] * _tear_period() / 100
        for selectors, declarations in stops
        if "animation-timing-function: cubic-bezier(0.55, 0, 1, 0.45)" in declarations
    ]

    assert times == sorted(times) and times[0] == 0 and times[-1] == 100
    assert eased == pytest.approx([2.9], abs=0.001)


def test_oil_tear_speeds_up_all_the_way_down_the_cheek() -> None:
    """From 1.2 s to 2.6 s the drop gets faster on every step, from rest, with no sudden slow-down (Sourcery, #1397)."""
    period = _tear_period()
    run = []
    for stops, declarations in _keyframe_stops("tear-drop"):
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
    """The written landing spot is on gear 1, inside its teeth, straight below the drip point."""
    land = _drop_at(3.35)[:2]
    drip = _drop_at(2.6)[:2]

    assert math.dist(land, GEAR_1[:2]) < GEAR_1[2]
    assert land[1] < GEAR_1[1], "it lands on the gear's top half"
    assert drip[0] == land[0] and drip[1] < land[1], "it falls straight down"


def test_oil_tear_drop_hides_between_tears() -> None:
    """After it lands the drop stays invisible (opacity 0, no size) until the next tear forms."""
    stops = _keyframe_stops("tear-drop")
    landed = [
        (selectors, declarations)
        for selectors, declarations in stops
        if selectors[0] * _tear_period() / 100 > 3.35 + 0.001
    ]

    assert landed and all("opacity: 0;" in declarations for _, declarations in landed)
    assert "scale(0, 0)" in stops[-1][1] and "scale(0, 0)" in stops[0][1]


def test_oil_tear_splash_bursts_when_the_drop_lands() -> None:
    """Five black droplets with grey outlines burst out at 3.35 s, at most about 110 units, and fade in 0.55 s."""
    droplets = re.findall(
        r'<circle class="tear-splash s(\d) anim tear" cx="([\d.-]+)" cy="([\d.-]+)" '
        r'r="([\d.]+)" fill="#000" stroke="#3d3d3d" stroke-width="4"/>',
        _machine_svg(),
    )
    period = _tear_period()

    assert [int(r) for *_, r in droplets] == [11, 10, 10, 11, 8]
    for number, cx, cy, _ in droplets:
        assert (float(cx), float(cy)) == TEAR_LAND
        stops = _keyframe_stops(f"tear-splash-{number}")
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
    """The drop is black with a grey outline and shine, and the tear is the machine's top layer."""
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
    assert path.get("d") == (
        "M0 -48 C11 -25 28 -4 28 14 A28 28 0 0 1 -28 14 C-28 -4 -11 -25 0 -48 Z"
    )
    assert (shine.tag, shine.get("fill")) == ("ellipse", "#3d3d3d")
    assert [shine.get(k) for k in ("cx", "cy", "rx", "ry")] == ["-11", "7", "5.5", "10"]
