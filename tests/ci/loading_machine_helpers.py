# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/loading_machine_helpers.py

"""
Readers of the loading-screen machine's written pages, shared by its tests (#1382).

The generator writes the machine into both web pages between marker pairs
(``.github/scripts/build_loading_machine.py``); its tests read the written CSS
and SVG back with these, not the generator's own constants, where they can.
``keyframe_track()`` and ``track_at()`` follow one number through a written
``@keyframes`` rule, as the browser interpolates it (#1390, #1392).
``load_generator()`` and ``machine_part()`` back the fixtures in ``conftest.py``.
"""

import importlib
import importlib.util
import math
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType

PROJECT_ROOT = Path(__file__).resolve().parents[2]


SCRIPT = PROJECT_ROOT / ".github" / "scripts" / "build_loading_machine.py"


PAGES = [PROJECT_ROOT / "custom_shell.html", PROJECT_ROOT / "test_shell.html"]


def load_generator() -> ModuleType:
    """
    Import the generator script as a module.

    Run as a script, Python puts the script's folder on the import path, so it
    finds its ``loading_machine`` package; loaded from its file, it doesn't, so
    the folder is added here first.

    Returns:
        ModuleType: The script, as a module.
    """
    if str(SCRIPT.parent) not in sys.path:
        sys.path.insert(0, str(SCRIPT.parent))
    spec = importlib.util.spec_from_file_location("build_loading_machine", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def machine_part(name: str) -> ModuleType:
    """
    One of the machine's part modules, e.g. ``conveyor``.

    Args:
        name: The module's name in ``.github/scripts/loading_machine/``.

    Returns:
        ModuleType: The module the generator uses, so a monkeypatch on it reaches the
            generator.
    """
    load_generator()
    return importlib.import_module(f"loading_machine.{name}")


def run_generator(*args: str | Path) -> subprocess.CompletedProcess[str]:
    """Run the generator as CI does."""
    return subprocess.run(
        [sys.executable, str(SCRIPT), *map(str, args)],
        capture_output=True,
        text=True,
        check=False,
    )


def marked_block(page: str, start: str, end: str) -> str:
    """Text between one marker pair."""
    return page.split(start, 1)[1].split(end, 1)[0]


PATH_STEP = re.compile(r"([MLAZ])([^MLAZ]*)")
"""One command of the generated path data (absolute M, L, A and Z only)."""


def machine_svg() -> str:
    """The marked SVG block of the player page."""
    return marked_block(
        PAGES[0].read_text(encoding="utf-8"),
        "<!-- LOADING-MACHINE:PARTS:START -->",
        "<!-- LOADING-MACHINE:PARTS:END -->",
    )


def written_css() -> str:
    """The marked CSS block of the player page, read without the generator."""
    return marked_block(
        PAGES[0].read_text(encoding="utf-8"),
        "/* LOADING-MACHINE:CSS:START */",
        "/* LOADING-MACHINE:CSS:END */",
    )


def path_commands(css_class: str) -> list[tuple[str, list[float]]]:
    """
    Commands of the path drawn with a class.

    Args:
        css_class: The class the path's marks are drawn with.

    Returns:
        list[tuple[str, list[float]]]: Each command and its numbers.
    """
    match = re.search(rf'<path class="{css_class} anim" d="([^"]+)"', machine_svg())
    assert match, f"no {css_class} path"
    return [
        (command, [float(n) for n in numbers.split()])
        for command, numbers in PATH_STEP.findall(match.group(1))
    ]


def path_length(steps: list[tuple[str, list[float]]]) -> float:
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


def keyframe_end(name: str, prop: str) -> float:
    """
    The number a ``@keyframes`` rule ends on (its 100% stop), for one property.

    Args:
        name: Animation name.
        prop: ``stroke-dashoffset`` or ``rotate`` (inside ``transform``).

    Returns:
        float: Pixels for ``stroke-dashoffset``, degrees for ``rotate``.
    """
    rule = re.search(rf"@keyframes {name} \{{(.*)", written_css())
    assert rule, f"no @keyframes {name}"
    pattern = {
        "stroke-dashoffset": r"100% \{ stroke-dashoffset: (-?[\d.]+)px; \}",
        "rotate": r"100% \{ transform: rotate\((-?[\d.]+)deg\); \}",
    }[prop]
    value = re.search(pattern, rule.group(1))
    assert value, f"{name} has no 100% {prop}"
    return float(value.group(1))


def dash_pattern(css_class: str) -> float:
    """
    Length of one mark and one gap on a belt.

    Args:
        css_class: The class the belt's marks are drawn with.

    Returns:
        float: The dash plus the gap.
    """
    match = re.search(
        rf'<path class="{css_class} anim" [^>]*stroke-dasharray="([\d.]+) ([\d.]+)"',
        machine_svg(),
    )
    assert match, f"no dash pattern on {css_class}"
    return float(match.group(1)) + float(match.group(2))


def turning_centre(css_class: str) -> tuple[float, float]:
    """
    The transform-origin of a turning part, from the written CSS.

    Args:
        css_class: The part's selector without the dot, e.g. ``conveyor-roller.left``.

    Returns:
        tuple[float, float]: The centre it turns about, in viewBox units.
    """
    match = re.search(
        rf"\.{re.escape(css_class)} \{{[^}}]*transform-origin: (-?[\d.]+)px"
        r" (-?[\d.]+)px;",
        written_css(),
    )
    assert match, f"no transform-origin for .{css_class}"
    return float(match.group(1)), float(match.group(2))


def keyframe_stops(name: str) -> list[tuple[list[float], str]]:
    """
    The stops of a written ``@keyframes`` rule.

    Args:
        name: Animation name.

    Returns:
        list[tuple[list[float], str]]: Each stop's percentages and declarations, in
            order.
    """
    rule = re.search(rf"@keyframes {name} \{{(.*)", written_css())
    assert rule, f"no @keyframes {name}"
    body = rule.group(1).split("\n", 1)[0]
    return [
        ([float(stop.strip()[:-1]) for stop in selectors.split(",")], declarations)
        for selectors, declarations in re.findall(r"([\d.%, ]+)\{([^}]*)\}", body)
    ]


TRANSLATE = re.compile(r"transform: translate\((-?[\d.]+)px, (-?[\d.]+)px\);")
"""A ``translate()`` at one stop: x and y."""


ROTATE = re.compile(r"transform: rotate\((-?[\d.]+)deg\);")
"""A ``rotate()`` at one stop: degrees."""


JUMP = "animation-timing-function: steps(1, start);"
"""
A stop that steps straight to the next one: a cart goes back, or a crate into the
hopper, unseen.
"""


def animation_duration(css_class: str) -> float:
    """
    Seconds per cycle of the machine's parts with a class, from the written CSS.

    Args:
        css_class: ``carts``, ``shutters`` or ``gate``.

    Returns:
        float: The ``animation-duration``.
    """
    match = re.search(
        rf"\.machine \.anim\.{css_class} \{{ animation-duration: ([\d.]+)s; \}}",
        written_css(),
    )
    assert match, f"no animation-duration for .anim.{css_class}"
    return float(match.group(1))


def keyframe_track(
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


def track_at(track: list[tuple[float, float, bool]], percent: float) -> float:
    """
    The number a track gives at a percentage, as the browser interpolates it.

    Args:
        track: From ``keyframe_track()``.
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
