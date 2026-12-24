# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_deploy_workflows.py

"""Structural tests for the itch.io production and staging deploy workflows."""

import hashlib
import os
import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = PROJECT_ROOT / ".github" / "workflows"
DEPLOY_SECRETS = {
    "ITCHIO_API_KEY": "${{ secrets.ITCHIO_API_KEY }}",
    "PRODUCTION_SALT": "${{ secrets.PRODUCTION_SALT }}",
}


def _load_workflow(name: str) -> dict[str, Any]:
    """Parse a workflow file from .github/workflows into a dictionary."""
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def _triggers(workflow: dict[str, Any]) -> dict[str, Any]:
    """Return the trigger mapping; PyYAML parses the ``on`` key as ``True``."""
    return workflow.get("on", workflow.get(True)) or {}


def _step_index(
    steps: list[dict[str, Any]], matches: Callable[[dict[str, Any]], bool], error: str
) -> int:
    """Return the first matching step index, or raise an assertion with error."""
    for index, step in enumerate(steps):
        if matches(step):
            return index
    raise AssertionError(error)


def test_step_index() -> None:
    """Find the first matching step or raise the supplied error."""
    steps = [{"name": "first"}, {"name": "second"}, {"name": "second"}]
    assert _step_index(steps, lambda step: step["name"] == "second", "missing") == 1
    with pytest.raises(AssertionError, match="missing"):
        _step_index(steps, lambda step: step["name"] == "absent", "missing")


def test_staging_deploy_is_dispatch_only() -> None:
    """Staging deploys only on manual dispatch, with read-only permissions."""
    workflow = _load_workflow("deploy_staging.yml")

    assert list(_triggers(workflow)) == ["workflow_dispatch"]
    assert workflow["permissions"] == {"contents": "read"}

    prepare = workflow["jobs"]["prepare"]
    assert prepare["permissions"] == {"contents": "read"}
    assert prepare["runs-on"] == "ubuntu-24.04"
    assert "timeout-minutes" in prepare
    assert "${{ steps.short-sha.outputs.short_sha }}" == prepare["outputs"]["short_sha"]
    short_sha_step = prepare["steps"][0]
    assert "set -euo pipefail" in short_sha_step["run"]
    assert "%.7s" in short_sha_step["run"]


def test_staging_deploy_targets_staging() -> None:
    """Staging calls the shared deploy with the staging environment and target."""
    workflow = _load_workflow("deploy_staging.yml")
    deploy = workflow["jobs"]["deploy"]

    assert deploy["with"]["environment"] == "itch-staging"
    assert deploy["with"]["itch_target"].endswith("sky-lock-assault-staging:web")
    assert deploy["with"]["version"] == (
        "staging-${{ needs.prepare.outputs.short_sha }}"
    )
    assert deploy["needs"] == ["prepare"]
    assert deploy["secrets"] == DEPLOY_SECRETS, "staging passes only the two named"


def test_production_deploy_targets_production() -> None:
    """Production keeps its environment and the existing main target."""
    workflow = _load_workflow("lint_test_deploy.yml")
    deploy = workflow["jobs"]["deploy-itch"]

    assert deploy["with"]["environment"] == "itch-production"
    assert deploy["with"]["itch_target"] == "ikostan/sky-lock-assault:main"
    assert deploy["secrets"] == DEPLOY_SECRETS, "production passes only the two named"


def test_deploy_job_uses_inputs() -> None:
    """The reusable deploy takes its environment and target from inputs."""
    workflow = _load_workflow("deploy_to_itch.yml")
    deploy = workflow["jobs"]["export-and-deploy"]
    triggers = _triggers(workflow)
    steps = deploy["steps"]
    matches = [
        step for step in steps if step.get("name") == "Deploy to itch.io with Butler"
    ]
    assert len(matches) == 1, "expected exactly one Butler deploy step"
    deploy_step = matches[0]

    assert deploy["environment"] == "${{ inputs.environment }}"
    assert deploy_step["env"]["ITCH_TARGET"] == "${{ inputs.itch_target }}"
    assert all("ikostan/" not in step.get("run", "") for step in steps)
    declared = triggers["workflow_call"]["secrets"]
    assert sorted(declared) == sorted(DEPLOY_SECRETS)
    assert all(secret["required"] is False for secret in declared.values())


def test_no_caller_passes_extra_secrets_to_deploy() -> None:
    """Every caller passes only ITCHIO_API_KEY and PRODUCTION_SALT, by name.

    ``secrets: inherit`` would hand every repository secret to branch code.
    A reusable workflow's secret is empty unless the caller passes it, even
    when it lives in an Environment, so staging must pass the two names too;
    the called job's Environment value then takes precedence.
    """
    expected = {
        "deploy_staging.yml": DEPLOY_SECRETS,
        "lint_test_deploy.yml": DEPLOY_SECRETS,
    }
    callers = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        workflow = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for job_id, job in (workflow.get("jobs") or {}).items():
            if str(job.get("uses", "")).endswith("deploy_to_itch.yml"):
                callers.append(path.name)
                assert path.name in expected, f"unexpected caller {path.name}"
                assert (
                    job.get("secrets") == expected[path.name]
                ), f"{path.name}:{job_id}"

    assert sorted(callers) == sorted(expected)


def test_butler_step_rejects_missing_api_key() -> None:
    """The Butler push fails fast when the environment has no ITCHIO_API_KEY."""
    workflow = _load_workflow("deploy_to_itch.yml")
    steps = workflow["jobs"]["export-and-deploy"]["steps"]
    matches = [
        step for step in steps if step.get("name") == "Deploy to itch.io with Butler"
    ]
    assert len(matches) == 1, "expected exactly one Butler deploy step"
    deploy_step = matches[0]
    run = deploy_step["run"]

    assert deploy_step["env"]["BUTLER_API_KEY"] == "${{ secrets.ITCHIO_API_KEY }}"
    assert deploy_step["env"]["DEPLOY_ENV"] == "${{ inputs.environment }}"
    assert '[ -z "${BUTLER_API_KEY:-}" ]' in run
    assert run.index("exit 1") < run.index("butler push")


def test_deploy_actions_are_sha_pinned() -> None:
    """Every deploy action is pinned to a full commit SHA."""
    steps = _load_workflow("deploy_to_itch.yml")["jobs"]["export-and-deploy"]["steps"]
    uses = [step["uses"] for step in steps if "uses" in step]
    assert uses
    for ref in uses:
        assert re.fullmatch(r"[^@\s]+@[0-9a-f]{40}", ref), ref


def test_deploy_values_reach_shell_through_env_only() -> None:
    """Expressions cannot be interpreted as shell source."""
    steps = _load_workflow("deploy_to_itch.yml")["jobs"]["export-and-deploy"]["steps"]
    for step in steps:
        assert "${{" not in step.get("run", ""), step.get("name")


def test_butler_checksum_runs_on_every_run(tmp_path: Path) -> None:
    """Both cache hits and misses verify the zip before extraction or execution."""
    steps = _load_workflow("deploy_to_itch.yml")["jobs"]["export-and-deploy"]["steps"]
    cache = steps[
        _step_index(
            steps,
            lambda step: step.get("id") == "cache-butler",
            "expected a Butler cache step",
        )
    ]
    assert cache["with"]["path"] == "butler.zip"
    assert cache["with"]["key"].endswith("-v2")
    verify_index = _step_index(
        steps,
        lambda step: "sha256sum -c" in step.get("run", ""),
        "expected a Butler checksum verification step",
    )
    verify = steps[verify_index]
    assert "if" not in verify
    assert "BUTLER_SHA256" in verify["run"]
    assert "butler.zip" in verify["run"]
    unzip_index = _step_index(
        steps,
        lambda step: "unzip butler.zip" in step.get("run", ""),
        "expected a step that unzips butler.zip",
    )
    execute_index = _step_index(
        steps,
        lambda step: "./butler/butler" in step.get("run", ""),
        "expected a Butler execution step",
    )
    assert verify_index < unzip_index < execute_index

    data = b"test archive"
    (tmp_path / "butler.zip").write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    for checksum, expected in ((digest, 0), ("0" * 64, 1)):
        result = subprocess.run(
            ["bash", "-c", verify["run"]],
            cwd=tmp_path,
            env={**os.environ, "BUTLER_SHA256": checksum},
            capture_output=True,
            check=False,
        )
        assert result.returncode == expected


@pytest.mark.parametrize(
    ("version", "valid"),
    [
        ("v1.2.3", True),
        ("staging-abcdef0", True),
        ("staging-" + "a" * 40, True),
        ("staging-abcdef", False),
        ("staging-" + "a" * 41, False),
        ('v1.0"; echo x', False),
        ("v1.2.3\n", False),
        ("v1.2.3/extra", False),
    ],
)
def test_version_is_checked_before_injection(version: str, valid: bool) -> None:
    """Only accepted version formats can reach project.godot injection."""
    steps = _load_workflow("deploy_to_itch.yml")["jobs"]["export-and-deploy"]["steps"]
    check_index = _step_index(
        steps,
        lambda step: step.get("name") == "Validate Version",
        "expected a Validate Version step",
    )
    injection_index = _step_index(
        steps,
        lambda step: step.get("name") == "Inject Version into project.godot",
        "expected an Inject Version into project.godot step",
    )
    check = steps[check_index]
    assert check_index < injection_index
    assert "if" not in check
    assert check["env"]["VERSION"] == "${{ inputs.version }}"
    assert steps[injection_index]["env"]["VERSION"] == "${{ inputs.version }}"
    result = subprocess.run(
        ["bash", "-c", check["run"]],
        env={**os.environ, "VERSION": version},
        capture_output=True,
        check=False,
    )
    assert (result.returncode == 0) is valid
