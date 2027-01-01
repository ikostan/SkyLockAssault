# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_run_blocks.py
"""No ${{ }} value is pasted into a shell script in any workflow (#1242)."""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_DIR = ROOT / ".github/workflows"
WORKFLOWS = sorted(
    path for path in WORKFLOW_DIR.iterdir() if path.suffix in (".yml", ".yaml")
)


def _steps(name: str) -> list[dict[str, Any]]:
    """Return every step of every job in one workflow."""
    workflow = yaml.safe_load((WORKFLOW_DIR / name).read_text(encoding="utf-8"))
    return [step for job in workflow["jobs"].values() for step in job.get("steps", [])]


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.name)
def test_no_expressions_in_run_blocks(path: Path) -> None:
    """GitHub pastes ${{ }} into the script first, so a value could become code."""
    bad = [
        step.get("name", step["run"])
        for step in _steps(path.name)
        if "${{" in step.get("run", "")
    ]
    assert not bad


@pytest.mark.parametrize(
    ("name", "step_name", "variable", "value"),
    (
        ("browser_test.yml", "Validate Artifact Integrity", "COMMIT_SHA", "github.sha"),
        ("browser_test.yml", "Run Sharded Tests", "TEST_PATH", "matrix.test_path"),
        (
            "browser_test.yml",
            "Preserve Baseline Profiling Metrics (#776)",
            "ARTIFACT_SUFFIX",
            "matrix.artifact_suffix",
        ),
        (
            "release_drafter.yml",
            "Validate release tag from release-drafter",
            "TAG_NAME",
            "steps.drafter.outputs.tag_name",
        ),
        (
            "test_ci_scripts.yml",
            "Test Godot Asset Infrastructure and Signature Verification",
            "GODOT_VERSION",
            "inputs.godot_version",
        ),
        ("yamllint.yml", "Analysing YML Files", "CONFIG_PATH", "inputs.config-path"),
    ),
)
def test_values_reach_the_script_through_env(
    name: str, step_name: str, variable: str, value: str
) -> None:
    """The step sets the variable from the right value, and the script reads it."""
    (step,) = (step for step in _steps(name) if step.get("name") == step_name)
    assert step["env"][variable] == f"${{{{ {value} }}}}"
    assert re.search(rf"\$\{{?{variable}\b", step["run"])


@pytest.mark.parametrize(
    ("name", "variable"),
    (("yamllint.yml", "CONFIG_PATH"), ("browser_test.yml", "TEST_PATH")),
)
def test_glob_values_stay_unquoted(name: str, variable: str) -> None:
    """Quoting these would stop the globs from expanding into file names."""
    scripts = "\n".join(step.get("run", "") for step in _steps(name))
    uses = [
        line
        for line in scripts.splitlines()
        if re.search(rf"(?:\(| )\${variable}\b", line)
        and not line.lstrip().startswith(("#", "echo"))
    ]
    assert uses, f"{variable} is not expanded unquoted"
    assert f'"${variable}"' not in scripts
