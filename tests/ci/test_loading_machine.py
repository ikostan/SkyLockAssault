# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_loading_machine.py

"""
Checks for the loading-screen machine generator (#1383): its pages, markers and rules.

``.github/scripts/build_loading_machine.py`` writes the machine into both
web pages between marker pairs. These tests keep the committed pages and the
generator in step, and hold the generator to its rules: keyframe stops within
0-100%, and motion only through the ``transform`` property, never the separate
``rotate`` / ``translate`` / ``scale`` properties (Chrome/Edge 90+). Each part
of the machine has its own test file: ``test_loading_machine_pump_conveyor.py``,
``test_loading_machine_tear.py``, ``test_loading_machine_railway.py``,
``test_loading_machine_crates.py`` and ``test_loading_machine_spit.py``.
"""

import re
from pathlib import Path
from types import ModuleType

import pytest

from tests.ci.loading_machine_helpers import (
    PAGES,
    marked_block,
    run_generator,
    written_css,
)

TEST_ONLY = re.compile(r"TEST-ONLY:(START|END)")


def test_check_passes_on_the_committed_pages() -> None:
    """Both pages are what the generator writes (CI's check)."""
    result = run_generator("--check")

    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("shell_file", PAGES, ids=lambda p: p.name)
def test_check_fails_on_a_hand_edited_page(shell_file: Path, tmp_path: Path) -> None:
    """
    A change inside the markers that the generator didn't write fails, naming the page.
    """
    copy = tmp_path / shell_file.name
    original = shell_file.read_bytes()
    stale = original.replace(b'r="48"', b'r="50"', 1)
    assert stale != original
    copy.write_bytes(stale)

    result = run_generator("--check", copy)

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

    assert run_generator("--check", copy).returncode == 0


def test_writing_fixes_a_stale_page(tmp_path: Path) -> None:
    """Running the generator on a hand-edited page restores the committed page."""
    copy = tmp_path / "test_shell.html"
    original = PAGES[1].read_text(encoding="utf-8")
    copy.write_text(original.replace('r="48"', 'r="50"', 1), encoding="utf-8")

    assert run_generator(copy).returncode == 0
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

    result = run_generator("--check", copy)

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
        assert marked_block(player, start, end) == marked_block(test, start, end)


def test_keyframe_stops_are_within_0_and_100_percent() -> None:
    """A browser drops stops outside 0-100% without a warning."""
    stops = [
        float(stop)
        for rule in re.findall(r"@keyframes [\w-]+ \{.*", written_css())
        for stop in re.findall(r"(-?\d+(?:\.\d+)?)%", rule)
    ]

    assert stops, "no keyframes found"
    assert all(0 <= stop <= 100 for stop in stops), sorted(set(stops))


def test_no_separate_transform_properties(generator: ModuleType) -> None:
    """No separate rotate / translate / scale properties: they need Chrome/Edge 104+."""
    found = generator.SEPARATE.findall(written_css())

    assert found == []


def test_gears_svg_has_the_fixed_size(generator: ModuleType) -> None:
    """
    Gears drawn 1.45x bigger, in an 829 px ``<svg>`` with room for the whole machine
    (#1382).
    """
    tag = generator.build_svg_tag()[0]

    assert 'viewBox="-650 0 2860 960"' in tag
    assert 'width="829"' in tag
    assert 'style="overflow: visible"' in tag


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

    result = run_generator("--check", *pages)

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

    result = run_generator("--check", copy)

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

    result = run_generator(stale_page, broken_page)

    assert result.returncode == 2
    assert broken_page.name in result.stderr
    assert stale_page.read_bytes() == stale, "nothing is written when a page fails"
    assert broken_page.read_bytes() == broken


GEAR_DURATION = re.compile(
    r"((?:\.g[1-5]\s*(?:,\s*)?)+)\{\s*animation-duration:\s*([\d.]+)s\s*;"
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
    """
    Boundary stops, from / to, lists, several lines and % values in declarations pass.
    """
    generator.validate_css(
        [
            "@keyframes a { 0% { opacity: 0; } 100.000% { opacity: 1; } }",
            (
                "@keyframes b {\n  from { transform: translate(-50%, 0); }\n"
                "  .5%, 55.0% { opacity: 0; }\n  to { transform: none; }\n}"
            ),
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
