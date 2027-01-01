# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_web_test_preset.py

"""
Structural tests for the web test presets and their HTML page (#1189).

CI runs Playwright on ``Web_test``, a threads-on copy of the player preset
``Web``. Local runs stay on ``Web_thread_off``. Both test presets use
``test_shell.html``, so sub-task 7 of #1184 can strip the test overlay from the
player page (``custom_shell.html``) without breaking CI or local runs.

These tests guard three things:

* ``Web_test`` stays a copy of ``Web``, so CI keeps testing the build that
  players get (for example, threads changed in one preset and not the other).
* Each preset uses the right page and feature tags.
* Every test-only part of ``test_shell.html`` sits inside a ``TEST-ONLY``
  marker pair, which sub-task 7's drift check relies on.
"""

import configparser
import re
from pathlib import Path

import pytest
import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PRESETS_PATH = PROJECT_ROOT / "export_presets.cfg"
TEST_SHELL_PATH = PROJECT_ROOT / "test_shell.html"
DEPLOY_WORKFLOW_PATH = PROJECT_ROOT / ".github" / "workflows" / "deploy_to_itch.yml"

TEST_SHELL = "res://test_shell.html"
PLAYER_SHELL = "res://custom_shell.html"

ALLOWED_DIFFERENCES = {
    "name",
    "custom_features",
    "export_path",
    "html/custom_html_shell",
}
"""The only settings in which ``Web_test`` may differ from ``Web``."""

MARKER = re.compile(r"TEST-ONLY:(START|END)")
HTML_MARKER = re.compile(r"^\s*<!-- TEST-ONLY:(START|END) -->\s*$")
CODE_MARKER = re.compile(r"^\s*/\* TEST-ONLY:(START|END) \*/\s*$")

TEST_ONLY_PARTS = {
    "test-button CSS rules": [
        'button, input[type="range"], select {',
        "#difficulty-slider, #log-level-select {",
        "#audio-back-button {",
        "#options-back-button {",
    ],
    "test buttons, sliders and checkboxes": [
        '<button id="start-button"',
        '<input id="master-slider"',
        '<input id="mute-master"',
        '<select id="log-level-select"',
        '<input id="fps-toggle"',
        '<button id="pause-main-menu-button"',
    ],
    "godotInitialized flag in the boot script": [
        "window.godotInitialized = true;",
    ],
    "click and change handlers for the test buttons": [
        "// Hook buttons/sliders to exposed Godot functions",
        "document.getElementById('start-button').onclick",
        "document.getElementById('pause-main-menu-button').onclick",
    ],
}
"""Lines from each of the four test-only parts that must sit inside a pair."""


class _CaseSensitiveParser(configparser.ConfigParser):
    """ConfigParser that keeps key case as Godot writes it."""

    def optionxform(self, optionstr: str) -> str:
        """Return the key unchanged instead of lowercasing it."""
        return optionstr


def _load_presets() -> dict[str, dict[str, str]]:
    """
    Parse export_presets.cfg into a dict of settings for each preset name.

    The root section (``[preset.N]``) and its ``[preset.N.options]`` section are
    merged; option keys such as ``html/custom_html_shell`` cannot clash with
    root keys.

    Returns:
        dict[str, dict[str, str]]: Preset name mapped to all of its settings.
    """
    parser = _CaseSensitiveParser(interpolation=None)
    parser.read(PRESETS_PATH, encoding="utf-8")

    presets: dict[str, dict[str, str]] = {}
    for section in parser.sections():
        if not re.fullmatch(r"preset\.\d+", section):
            continue
        settings = dict(parser[section])
        options = f"{section}.options"
        if parser.has_section(options):
            settings.update(parser[options])
        name = settings["name"].strip('"')
        assert name not in presets, f"duplicate preset name: {name}"
        presets[name] = settings
    return presets


@pytest.fixture(scope="module")
def presets() -> dict[str, dict[str, str]]:
    """Parse export_presets.cfg once for all tests in this module."""
    return _load_presets()


@pytest.fixture(scope="module")
def test_shell_lines() -> list[str]:
    """Read test_shell.html once for all tests in this module."""
    return TEST_SHELL_PATH.read_text(encoding="utf-8").splitlines()


def _marker_pairs(lines: list[str]) -> list[tuple[int, int]]:
    """
    Return the (start, end) line indexes of every TEST-ONLY marker pair.

    Fails if a marker is unmatched, nested, or shares a line with other code.

    Args:
        lines: The lines of test_shell.html.

    Returns:
        list[tuple[int, int]]: Zero-based indexes of each START and its END.
    """
    pairs: list[tuple[int, int]] = []
    open_at: int | None = None
    for index, line in enumerate(lines):
        match = MARKER.search(line)
        if not match:
            continue
        assert HTML_MARKER.match(line) or CODE_MARKER.match(
            line
        ), f"line {index + 1}: a marker must be alone on its line: {line.strip()}"
        if match.group(1) == "START":
            if open_at is not None:
                pytest.fail(
                    f"line {index + 1}: nested START (open since line {open_at + 1})"
                )
            open_at = index
        else:
            if open_at is None:
                pytest.fail(f"line {index + 1}: END without START")
            pairs.append((open_at, index))
            open_at = None
    if open_at is not None:
        pytest.fail(f"line {open_at + 1}: START without END")
    return pairs


def test_all_four_web_presets_exist(presets: dict[str, dict[str, str]]) -> None:
    """The player, CI, local-test and benchmark presets are all defined."""
    assert {"Web", "Web_test", "Web_thread_off", "Web_benchmark"} <= set(presets)


def test_web_test_matches_web_except_allowed_settings(
    presets: dict[str, dict[str, str]],
) -> None:
    """Web_test is a copy of Web apart from name, features, path and page."""
    web = presets["Web"]
    web_test = presets["Web_test"]

    assert set(web) == set(web_test), "Web and Web_test have different settings"
    differing = {key for key in web if web[key] != web_test[key]}
    assert (
        differing <= ALLOWED_DIFFERENCES
    ), f"Web_test drifted from Web in: {sorted(differing - ALLOWED_DIFFERENCES)}"


def test_web_test_keeps_threads_and_its_own_export_path(
    presets: dict[str, dict[str, str]],
) -> None:
    """CI must test the threaded build and must not overwrite the player export."""
    web_test = presets["Web_test"]

    assert web_test["variant/thread_support"] == "true"
    assert web_test["export_path"] == '"export/web_test/index.html"'


def test_web_thread_off_keeps_its_local_export(
    presets: dict[str, dict[str, str]],
) -> None:
    """Local browser runs still use an unthreaded export at their existing path."""
    local = presets["Web_thread_off"]

    assert local["variant/thread_support"] == "false"
    assert local["export_path"] == '"export/web_thread_off/index.html"'


@pytest.mark.parametrize("name", ["Web_test", "Web_thread_off"])
def test_test_presets_use_test_shell_and_ci_feature(
    presets: dict[str, dict[str, str]], name: str
) -> None:
    """Both test presets use test_shell.html and carry the ci feature tag."""
    assert presets[name]["html/custom_html_shell"] == f'"{TEST_SHELL}"'
    assert presets[name]["custom_features"] == '"ci"'


@pytest.mark.parametrize("name", ["Web", "Web_benchmark"])
def test_player_and_benchmark_presets_use_player_shell(
    presets: dict[str, dict[str, str]], name: str
) -> None:
    """The player and benchmark builds keep custom_shell.html."""
    assert presets[name]["html/custom_html_shell"] == f'"{PLAYER_SHELL}"'


def test_player_preset_has_no_ci_feature(presets: dict[str, dict[str, str]]) -> None:
    """The committed player preset never carries the ci feature tag."""
    features = presets["Web"]["custom_features"].strip('"').split(",")

    assert "ci" not in [feature.strip() for feature in features]


def test_web_test_export_dir_is_gitignored() -> None:
    """Local Web_test exports must not show up as untracked files."""
    gitignore = (PROJECT_ROOT / ".gitignore").read_text(encoding="utf-8")

    assert "export/web_test/**" in gitignore.splitlines()


def test_test_only_markers_are_paired_and_not_nested(
    test_shell_lines: list[str],
) -> None:
    """Every TEST-ONLY:START has a matching END, with no nesting."""
    pairs = _marker_pairs(test_shell_lines)

    assert pairs, "test_shell.html has no TEST-ONLY markers"


def test_markers_use_the_comment_syntax_of_their_context(
    test_shell_lines: list[str],
) -> None:
    """HTML comments outside <style>/<script>; /* */ comments inside them."""
    in_code = False
    for index, line in enumerate(test_shell_lines):
        if re.search(r"<(style|script)\b(?![^>]*\bsrc=)", line):
            in_code = True
        if MARKER.search(line):
            if in_code:
                assert CODE_MARKER.match(line), f"line {index + 1}: use /* */ here"
            else:
                assert HTML_MARKER.match(line), f"line {index + 1}: use <!-- --> here"
        if re.search(r"</(style|script)>", line):
            in_code = False


@pytest.mark.parametrize("part", sorted(TEST_ONLY_PARTS))
def test_each_test_only_part_is_inside_a_marker_pair(
    test_shell_lines: list[str], part: str
) -> None:
    """Each of the four test-only parts is wrapped in TEST-ONLY markers."""
    pairs = _marker_pairs(test_shell_lines)

    for snippet in TEST_ONLY_PARTS[part]:
        found = [i for i, line in enumerate(test_shell_lines) if snippet in line]
        assert found, f"{part}: '{snippet}' not found in test_shell.html"
        for index in found:
            assert any(
                start < index < end for start, end in pairs
            ), f"{part}: line {index + 1} ('{snippet}') is outside TEST-ONLY markers"


def _overlay_ids(lines: list[str], pairs: list[tuple[int, int]]) -> set[str]:
    """
    Return every element ID declared inside a TEST-ONLY pair.

    Args:
        lines: The lines of test_shell.html.
        pairs: The TEST-ONLY marker pairs from ``_marker_pairs``.

    Returns:
        set[str]: The IDs of the test overlay elements.
    """
    return {
        element_id
        for start, end in pairs
        for line in lines[start + 1 : end]
        for element_id in re.findall(r'\bid="([^"]+)"', line)
    }


def test_every_reference_to_an_overlay_element_is_inside_markers(
    test_shell_lines: list[str],
) -> None:
    """Each line that names a test overlay element sits inside a TEST-ONLY pair.

    The IDs come from the marked overlay HTML itself, so a new test button is
    covered without editing this test. This catches a handler, CSS rule or
    element that names one of those IDs but was left outside the markers: after
    #1193 strips the marked blocks, it would point at an element that no longer
    exists.
    """
    pairs = _marker_pairs(test_shell_lines)
    ids = _overlay_ids(test_shell_lines, pairs)

    # Sanity check that the IDs were found: a few from each overlay group.
    assert {
        "start-button",
        "master-slider",
        "mute-music",
        "log-level-select",
        "options-back-button",
        "fps-toggle",
        "pause-main-menu-button",
    } <= ids

    reference = re.compile(
        r"""(?:\bid="|getElementById\(['"]|#)("""
        + "|".join(re.escape(element_id) for element_id in sorted(ids))
        + r""")(?![\w-])"""
    )
    outside = [
        f"line {index + 1}: {line.strip()[:80]}"
        for index, line in enumerate(test_shell_lines)
        if reference.search(line)
        and not any(start < index < end for start, end in pairs)
    ]
    assert not outside, "overlay elements named outside TEST-ONLY:\n" + "\n".join(
        outside
    )


def test_player_page_parts_stay_outside_markers(
    test_shell_lines: list[str],
) -> None:
    """The GPU warning, loading screen and boot code are not marked test-only."""
    pairs = _marker_pairs(test_shell_lines)
    player_snippets = [
        "#loading {",
        "#gpu-warning-modal {",
        '<div id="gpu-warning-modal"',
        '<div id="loading"',
        "function bootEngine() {",
        "engine.startGame()",
        "(function checkGpuHardwareAcceleration() {",
    ]

    for snippet in player_snippets:
        found = [i for i, line in enumerate(test_shell_lines) if snippet in line]
        assert found, f"'{snippet}' not found in test_shell.html"
        for index in found:
            assert not any(
                start < index < end for start, end in pairs
            ), f"line {index + 1} ('{snippet}') is player code inside TEST-ONLY"


def test_itch_deploy_exports_only_the_salted_player_preset() -> None:
    """The itch.io deployment ships Web, with the real salt, and never a test preset.

    The test presets carry ``ci``, which skips the missing-salt guard in
    ``Globals._get_encryption_key()``. This keeps that from reaching players: the
    deployment must export only ``Web``, inject the salt before the export, and
    never add ``ci`` to the presets.
    """
    text = DEPLOY_WORKFLOW_PATH.read_text(encoding="utf-8")
    workflow = yaml.safe_load(text)
    # A job that calls a local workflow has no steps.
    steps = [step for job in workflow["jobs"].values() for step in job.get("steps", [])]
    exports = [
        index
        for index, step in enumerate(steps)
        if str(step.get("uses", "")).startswith("firebelley/godot-export@")
    ]
    salts = [
        index
        for index, step in enumerate(steps)
        if "inject_salt.sh" in step.get("run", "")
    ]

    assert len(exports) == 1, "expected exactly one Godot export step"
    assert steps[exports[0]]["with"]["presets_to_export"] == "Web"
    assert salts, "the deployment never runs inject_salt.sh"
    assert salts[0] < exports[0], "inject_salt.sh must run before the export"
    for name in ("Web_test", "Web_thread_off", "Web_benchmark"):
        assert name not in text, f"the deployment mentions the {name} preset"
    assert "inject_ci_flag" not in text, "the deployment must not add ci to the presets"
