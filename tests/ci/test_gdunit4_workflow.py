# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_gdunit4_workflow.py
"""Structural tests for .github/workflows/gdunit4_tests.yml (Issue #1003).

Locks in the post-cleanup shape: the strip step delegates to the tested script,
the job requests no unused permissions, and every action is SHA-pinned. Also runs
the install step's inline Python that turns GDScript warnings off (Issue #1271).
"""

import re
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest
import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_PATH = PROJECT_ROOT / ".github" / "workflows" / "gdunit4_tests.yml"
STRIP_SCRIPT = ".github/scripts/strip_gdunit4_coverage.py"
SHA_PINNED = re.compile(r"^[\w.-]+/[\w.-]+@[0-9a-f]{40}$")
INSTALL_STEP = "Install GDUnit4 Core"
WARNINGS_SWITCH = re.compile(r"^gdscript/warnings/enable=(.*)$", re.MULTILINE)
OTHER_WARNING_LINES = (
    "gdscript/warnings/untyped_declaration=1\n"
    "gdscript/warnings/return_value_discarded=1\n"
)


@pytest.fixture(scope="module")
def unit_test_job() -> dict[str, Any]:
    """Parse the workflow once and return the unit-test job."""
    with open(WORKFLOW_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f)["jobs"]["unit-test"]


def test_strip_step_runs_extracted_script(unit_test_job: dict[str, Any]) -> None:
    """The strip step calls the tested script instead of inline Python."""
    steps = {s.get("name"): s for s in unit_test_job["steps"]}
    step = steps["Strip gdUnit4-coverage From CI Project Config"]

    assert STRIP_SCRIPT in step["run"]
    assert (PROJECT_ROOT / STRIP_SCRIPT).is_file()


def test_job_requests_no_checks_permission(unit_test_job: dict[str, Any]) -> None:
    """No step uses the Checks API, so checks:write must not come back."""
    assert "checks" not in unit_test_job.get("permissions", {})


def test_all_actions_are_sha_pinned(unit_test_job: dict[str, Any]) -> None:
    """Every third-party action is pinned to a full 40-character commit SHA."""
    uses = [s["uses"] for s in unit_test_job["steps"] if "uses" in s]

    assert uses, "expected at least one action step"
    for ref in uses:
        assert SHA_PINNED.match(ref), f"not SHA-pinned: {ref}"


@pytest.mark.parametrize(
    "workflow_name",
    [
        "gdunit4_tests.yml",
        "gut_tests.yml",
        "lint_test_on_pull.yml",
        "lint_test_deploy.yml",
    ],
)
def test_changed_workflows_do_not_grant_checks_permission(workflow_name):
    """Both reusable workflows and their callers must keep the reduced permissions."""
    path = PROJECT_ROOT / ".github" / "workflows" / workflow_name
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
    scopes = [workflow, *workflow["jobs"].values()]

    for scope in scopes:
        permissions = scope.get("permissions", {})
        assert isinstance(permissions, dict), "Avoid blanket write-all permissions"
        assert "checks" not in permissions


def test_cleanup_precedes_import_and_test_execution(unit_test_job):
    """Missing coverage hooks must be removed before Godot can load the project."""
    steps = unit_test_job["steps"]
    cleanup_index = next(
        (i for i, step in enumerate(steps) if STRIP_SCRIPT in step.get("run", "")),
        None,
    )
    if cleanup_index is None:
        pytest.fail(f"No step runs {STRIP_SCRIPT}")
    import_indices = [
        i for i, step in enumerate(steps) if "--headless" in step.get("run", "")
    ]
    assert import_indices, "Expected Godot import/test steps"
    assert all(cleanup_index < index for index in import_indices)
    assert steps[cleanup_index].get("continue-on-error", False) is False
    assert unit_test_job["permissions"] == {"contents": "read"}


def _warnings_off_snippet(job: dict[str, Any]) -> str:
    """Return the inline Python of the install step, dedented and runnable."""
    steps = {s.get("name"): s for s in job["steps"]}
    run = steps[INSTALL_STEP]["run"]
    match = re.search(r"python3 -c '\n(.*?)\n\s*'\n", run, re.DOTALL)
    assert match, f"no inline python3 -c block in {INSTALL_STEP!r}"
    return textwrap.dedent(match.group(1))


@pytest.mark.parametrize(
    "project_text",
    [
        pytest.param(
            "[debug]\n\ngdscript/warnings/enable=true\n" + OTHER_WARNING_LINES,
            id="switch_on",
        ),
        pytest.param(
            "[debug]\n\ngdscript/warnings/enable=false\n" + OTHER_WARNING_LINES,
            id="switch_off",
        ),
        pytest.param("[debug]\n\n" + OTHER_WARNING_LINES, id="no_switch"),
        pytest.param('[application]\n\nconfig/name="X"\n', id="no_debug_section"),
    ],
)
def test_install_step_turns_gdscript_warnings_off(
    unit_test_job: dict[str, Any], tmp_path: Path, project_text: str
) -> None:
    """gdUnit4 runs with -d, which reports warnings as test errors (Issue #1271).

    The step must leave exactly one switch, set to false: Godot keeps the last
    value of a repeated key, so an added line would lose to an existing true.
    """
    project = tmp_path / "project.godot"
    project.write_text(project_text, encoding="utf-8")

    subprocess.run(
        [sys.executable, "-c", _warnings_off_snippet(unit_test_job)],
        cwd=tmp_path,
        check=True,
        timeout=30,
    )

    result = project.read_text(encoding="utf-8")
    assert WARNINGS_SWITCH.findall(result) == ["false"]
    if "untyped_declaration" in project_text:
        assert OTHER_WARNING_LINES in result
