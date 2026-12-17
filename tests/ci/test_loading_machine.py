# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_loading_machine.py

"""
Checks for the loading-screen machine generator (#1383).

``.github/scripts/build_loading_machine.py`` writes the machine into both
web pages between marker pairs. These tests keep the committed pages and the
generator in step, and hold the generator to its rules: keyframe stops within
0-100%, and only the ``transform`` property animated (Chrome/Edge 90+).
"""

import importlib.util
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType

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
    copy.write_text(
        shell_file.read_text(encoding="utf-8").replace('r="48"', 'r="50"', 1),
        encoding="utf-8",
    )

    result = _run("--check", copy)

    assert result.returncode == 1
    assert shell_file.name in result.stderr
    assert copy.read_text(encoding="utf-8") != shell_file.read_text(
        encoding="utf-8"
    ), "--check must not write"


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


def test_only_transform_is_animated(generator: ModuleType) -> None:
    """No separate rotate / translate / scale properties: they need Chrome/Edge 104+."""
    found = re.findall(
        r"(?<![\w-])(rotate|translate|scale)\s*:", _machine_css(generator)
    )

    assert found == []


@pytest.mark.parametrize(
    ("bad_css", "message"),
    [
        ("@keyframes x { 0% { opacity: 0; } 105% { opacity: 1; } }", "outside 0-100%"),
        (".x { rotate: 10deg; }", "Chrome/Edge 104+"),
        (".x { translate: 1px 2px; }", "Chrome/Edge 104+"),
        (".x { scale: 2; }", "Chrome/Edge 104+"),
    ],
    ids=["stop-past-100", "rotate", "translate", "scale"],
)
def test_validator_rejects_broken_css(
    generator: ModuleType, bad_css: str, message: str
) -> None:
    """The generator refuses to write CSS that breaks its rules."""
    with pytest.raises(ValueError, match=message):
        generator.validate_css([bad_css])


def test_gears_svg_has_the_fixed_size(generator: ModuleType) -> None:
    """1.45x the old 256 px gears, with room for the whole machine (#1382)."""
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
