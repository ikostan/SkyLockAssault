# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_player_shell.py

"""
Structural checks for the player page, ``custom_shell.html`` (#1193).

Players (``Web``) and the benchmark (``Web_benchmark``) use ``custom_shell.html``.
The test builds use ``test_shell.html``, which is the same page plus the test
overlay, each part wrapped in ``TEST-ONLY`` markers (#1189).

These tests guard two things:

* Drift check: ``test_shell.html`` with every ``TEST-ONLY`` block removed is
  identical to ``custom_shell.html``, so a change to a player-facing part of one
  page can't miss the other.
* Player-page check: ``custom_shell.html`` has no markers, no test overlay
  elements, no ``window.*`` test callbacks and no ``window.godotInitialized``,
  and still has every part players see.
"""

import re
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
TEST_SHELL_PATH = PROJECT_ROOT / "test_shell.html"
PLAYER_SHELL_PATH = PROJECT_ROOT / "custom_shell.html"

MARKER = re.compile(r"TEST-ONLY:(START|END)")

TEST_CALLBACKS = re.compile(
    r"\bwindow\.(\w+Pressed|change\w+|toggle\w+|godotInitialized)\b"
)
"""The ``window.*`` names the test overlay and Playwright use."""

PLAYER_PARTS = [
    '<div id="gpu-warning-modal"',
    '<button id="gpu-warning-dismiss-btn">',
    "#gpu-warning-dismiss-btn {",
    '<div id="loading"',
    "#loading {",
    '<canvas id="canvas"',
    '<script src="$GODOT_URL"></script>',
    "$GODOT_CONFIG",
    "onProgress: function(current, total)",
    "function bootEngine() {",
    "engine.startGame()",
    "(function checkGpuHardwareAcceleration() {",
]
"""Parts of the page that players see or that start the game."""


def _strip_test_only(text: str) -> str:
    """
    Remove every TEST-ONLY block, marker lines included.

    Fails on a nested or unmatched marker, so a broken pair can't make the
    drift check compare the wrong text.

    Args:
        text: The contents of test_shell.html.

    Returns:
        str: The page as players should get it.
    """
    kept: list[str] = []
    open_at: int | None = None
    for number, line in enumerate(text.splitlines(keepends=True), start=1):
        match = MARKER.search(line)
        if match is None:
            if open_at is None:
                kept.append(line)
            continue
        if match.group(1) == "START":
            if open_at is not None:
                pytest.fail(f"line {number}: nested START (open since line {open_at})")
            open_at = number
        else:
            if open_at is None:
                pytest.fail(f"line {number}: END without START")
            open_at = None
    if open_at is not None:
        pytest.fail(f"line {open_at}: START without END")
    return "".join(kept)


def _test_only_ids(text: str) -> set[str]:
    """
    Return every element ID declared inside a TEST-ONLY block.

    Args:
        text: The contents of test_shell.html.

    Returns:
        set[str]: The IDs of the test overlay elements.
    """
    ids: set[str] = set()
    inside = False
    for line in text.splitlines():
        match = MARKER.search(line)
        if match:
            inside = match.group(1) == "START"
        elif inside:
            ids.update(re.findall(r'\bid="([^"]+)"', line))
    return ids


@pytest.fixture(scope="module")
def test_shell() -> str:
    """Read test_shell.html once for all tests in this module."""
    return TEST_SHELL_PATH.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def player_shell() -> str:
    """Read custom_shell.html once for all tests in this module."""
    return PLAYER_SHELL_PATH.read_text(encoding="utf-8")


def test_test_shell_without_test_only_blocks_is_the_player_shell(
    test_shell: str, player_shell: str
) -> None:
    """Drift check: the two pages differ only by the TEST-ONLY blocks."""
    stripped = _strip_test_only(test_shell)

    if stripped != player_shell:
        stripped_lines = stripped.splitlines(keepends=True)
        player_lines = player_shell.splitlines(keepends=True)
        for number, (expected, actual) in enumerate(
            zip(stripped_lines, player_lines), start=1
        ):
            if expected != actual:
                pytest.fail(
                    f"custom_shell.html line {number} drifted from test_shell.html:\n"
                    f"  test_shell (stripped): {expected!r}\n"
                    f"  custom_shell:          {actual!r}"
                )
        pytest.fail(
            "custom_shell.html and the stripped test_shell.html differ in length: "
            f"{len(player_lines)} vs {len(stripped_lines)} lines "
            "(check the final newline too)"
        )


def test_player_shell_has_no_test_only_markers(player_shell: str) -> None:
    """Markers belong to test_shell.html only."""
    lines = [
        f"line {number}: {line.strip()}"
        for number, line in enumerate(player_shell.splitlines(), start=1)
        if MARKER.search(line)
    ]

    assert not lines, "TEST-ONLY markers in custom_shell.html:\n" + "\n".join(lines)


def test_player_shell_has_no_test_overlay_elements(
    test_shell: str, player_shell: str
) -> None:
    """No overlay element is declared, styled or looked up in the player page.

    The IDs come from the marked overlay in test_shell.html, so a new test
    button is covered without editing this test.
    """
    ids = _test_only_ids(test_shell)
    # Sanity check that the IDs were found: a few from each overlay group.
    assert {
        "start-button",
        "master-slider",
        "mute-music",
        "log-level-select",
        "options-back-button",
        "fps-toggle",
        "pause-resume-button",
        "pause-main-menu-button",
    } <= ids

    reference = re.compile(
        r"""(?:\bid="|getElementById\(['"]|#)("""
        + "|".join(re.escape(element_id) for element_id in sorted(ids))
        + r""")(?![\w-])"""
    )
    found = [
        f"line {number}: {line.strip()[:80]}"
        for number, line in enumerate(player_shell.splitlines(), start=1)
        if reference.search(line)
    ]

    assert not found, "test overlay elements in custom_shell.html:\n" + "\n".join(found)


def test_player_shell_has_only_the_gpu_warning_control(player_shell: str) -> None:
    """The GPU warning button is the page's only button, input or select."""
    controls = re.findall(r"<(button|input|select)\b[^>]*>", player_shell)

    assert controls == ["button"], f"unexpected controls: {controls}"
    assert '<button id="gpu-warning-dismiss-btn">' in player_shell


def test_player_shell_has_no_test_callbacks(player_shell: str) -> None:
    """No window.*Pressed, window.change*, window.toggle* or godotInitialized."""
    found = [
        f"line {number}: {match.group(0)}"
        for number, line in enumerate(player_shell.splitlines(), start=1)
        for match in TEST_CALLBACKS.finditer(line)
    ]

    assert not found, "test callbacks in custom_shell.html:\n" + "\n".join(found)


@pytest.mark.parametrize("snippet", PLAYER_PARTS)
def test_player_shell_keeps_every_player_part(player_shell: str, snippet: str) -> None:
    """The GPU warning, loading screen, boot script and telemetry stay."""
    assert snippet in player_shell, f"'{snippet}' missing from custom_shell.html"


@pytest.mark.parametrize(
    "path", [TEST_SHELL_PATH, PLAYER_SHELL_PATH], ids=lambda p: p.name
)
def test_gpu_warning_button_resets_its_border(path: Path) -> None:
    """Both pages set ``border: none !important`` on the GPU warning button.

    In test_shell.html the overlay rule for every ``button`` also sets
    ``border: none``; without its own rule, the button in custom_shell.html
    would get the browser's default border and look different.
    """
    text = path.read_text(encoding="utf-8")
    rule = re.search(r"#gpu-warning-dismiss-btn \{(?P<body>[^}]*)\}", text)

    assert rule, f"no #gpu-warning-dismiss-btn rule in {path.name}"
    assert "border: none !important;" in rule.group("body")
