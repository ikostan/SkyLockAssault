# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_deploy_workflows.py

"""Structural tests for the itch.io production and staging deploy workflows."""

from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = PROJECT_ROOT / ".github" / "workflows"


def _load_workflow(name: str) -> dict[str, Any]:
    """Parse a workflow file from .github/workflows into a dictionary."""
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def _triggers(workflow: dict[str, Any]) -> dict[str, Any]:
    """Return the trigger mapping; PyYAML parses the ``on`` key as ``True``."""
    return workflow.get("on", workflow.get(True)) or {}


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
    assert deploy["secrets"] == "inherit"


def test_production_deploy_targets_production() -> None:
    """Production keeps its environment and the existing main target."""
    workflow = _load_workflow("lint_test_deploy.yml")
    deploy = workflow["jobs"]["deploy-itch"]

    assert deploy["with"]["environment"] == "itch-production"
    assert deploy["with"]["itch_target"] == "ikostan/sky-lock-assault:main"
    assert deploy["secrets"] == "inherit"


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
    assert "secrets" not in triggers["workflow_call"]
