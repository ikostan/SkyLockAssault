# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# \tests\ci\test_workflow_permissions.py

"""Least-privilege checks for the permissions of GitHub Actions workflows."""

import pathlib

import pytest
import yaml

WORKFLOWS = pathlib.Path(__file__).resolve().parents[2] / ".github" / "workflows"
MAIN = "lint_test_deploy.yml"

READ = {"contents": "read"}
# Jobs that check nothing out and call no GitHub API, so they get no token scope.
NO_TOKEN_JOBS = {("deploy_to_itch.yml", "push")}
SARIF = {"actions": "read", "contents": "read", "security-events": "write"}

EXPECTED_JOB_GRANTS = {
    "gdlint": READ,
    "readmelint": READ,
    "yamllint": {"contents": "read", "pull-requests": "read"},
    "tests_ubuntu_24": READ,
    "tests_ubuntu_26": READ,
    "trivy": {"contents": "read", "security-events": "write"},
    "benchmark": READ,
    "benchmark_baselines": {
        "contents": "write",
        "pull-requests": "read",
        "actions": "read",
    },
    "release_drafter": {"contents": "write", "pull-requests": "write"},
    "deploy-itch": SARIF,
}


def _load(name):
    """Parse a workflow file from .github/workflows into a dict."""
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def test_main_pipeline_floor_is_read_only():
    """The workflow-level permissions are exactly contents: read."""
    assert _load(MAIN)["permissions"] == READ


def test_main_pipeline_job_grants():
    """Each job's permissions match the table exactly."""
    jobs = _load(MAIN)["jobs"]
    actual = {name: job.get("permissions") for name, job in jobs.items()}
    assert actual == EXPECTED_JOB_GRANTS


@pytest.mark.parametrize(
    "name", ["gdlint.yml", "lint_readme.yml", "deploy_to_itch.yml"]
)
def test_called_workflows_default_to_read(name):
    """Every job gets contents: read, or nothing; the CodeQL call gets SARIF."""
    for job_name, job in _load(name)["jobs"].items():
        if (name, job_name) in NO_TOKEN_JOBS:
            expected = {}
        elif (name, job_name) == ("deploy_to_itch.yml", "codeql"):
            expected = SARIF
        else:
            expected = READ
        assert job.get("permissions") == expected, f"{name}:{job_name}"


def test_staging_deploy_is_least_privilege():
    """Staging is read-only, except what the deploy needs for its CodeQL job."""
    staging = _load("deploy_staging.yml")
    assert staging["permissions"] == READ
    actual = {name: job.get("permissions") for name, job in staging["jobs"].items()}
    assert actual == {"prepare": READ, "deploy": SARIF}


def test_deploy_callers_never_forward_inherited_secrets():
    """No caller of deploy_to_itch.yml uses `secrets: inherit`."""
    for name in ("lint_test_deploy.yml", "deploy_staging.yml"):
        for job_name, job in _load(name)["jobs"].items():
            if job.get("uses", "").endswith("deploy_to_itch.yml"):
                assert job.get("secrets") != "inherit", f"{name}:{job_name}"


def test_no_blanket_permissions():
    """No workflow or job uses write-all, read-all or a plain string."""
    for path in sorted(WORKFLOWS.glob("*.yml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        blocks = [("workflow", data.get("permissions"))]
        blocks += [(n, j.get("permissions")) for n, j in data["jobs"].items()]
        for where, perms in blocks:
            if perms is not None:
                assert isinstance(perms, dict), f"{path.name}:{where}"


@pytest.mark.parametrize(
    "path",
    sorted(WORKFLOWS.glob("*.y*ml")),
    ids=lambda p: p.name,
)
def test_every_workflow_has_read_only_default(path):
    """The workflow-level permissions block exists and grants no write access."""
    perms = yaml.safe_load(path.read_text(encoding="utf-8")).get("permissions")
    assert isinstance(perms, dict), f"{path.name} has no workflow-level permissions"
    assert "write" not in perms.values(), f"{path.name} grants write access"
