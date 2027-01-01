# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_pr_security_checks.py

"""Checks that every PR gets the security scans and cannot merge without them."""

import os
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
SCANS = ("trivy", "dependency_review")
NOT_FORK = (
    "github.event_name != 'pull_request' || "
    "github.event.pull_request.head.repo.full_name == github.repository"
)


def _load(name: str) -> dict[str, Any]:
    """Parse a workflow file from .github/workflows."""
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def _jobs() -> dict[str, Any]:
    """Return the PR pipeline's jobs."""
    return _load("lint_test_on_pull.yml")["jobs"]


@pytest.mark.parametrize(
    "job_id,workflow,grants",
    [
        ("trivy", "trivy.yml", {"contents": "read", "security-events": "write"}),
        ("dependency_review", "dependency_review.yml", {"contents": "read"}),
    ],
)
def test_pr_pipeline_runs_the_scan_on_every_pr(
    job_id: str, workflow: str, grants: dict[str, str]
) -> None:
    """No condition or dependency can skip the scan, and grants are minimal."""
    job = _jobs()[job_id]

    assert job["uses"] == f"./.github/workflows/{workflow}"
    assert job["permissions"] == grants
    assert "if" not in job
    assert "needs" not in job


def test_gate_waits_for_the_scans() -> None:
    """The required check cannot report before both scans finish."""
    gate = _jobs()["ci_tests_gate"]

    assert set(SCANS) <= set(gate["needs"])
    assert gate["if"] == "${{ always() }}"
    env = gate["steps"][0]["env"]
    assert env["TRIVY"] == "${{ needs.trivy.result }}"
    assert env["DEPENDENCIES"] == "${{ needs.dependency_review.result }}"


@pytest.mark.parametrize("name", ["TRIVY", "DEPENDENCIES"])
@pytest.mark.parametrize("result", ["success", "failure", "cancelled", "skipped", ""])
def test_gate_passes_only_when_the_scan_succeeds(name: str, result: str) -> None:
    """Run the gate's script: anything but success blocks the merge."""
    script = _jobs()["ci_tests_gate"]["steps"][0]["run"]
    env = {
        **os.environ,
        "DETECT": "success",
        "NEEDED": "false",
        "RESULT": "skipped",
        "TRIVY": "success",
        "DEPENDENCIES": "success",
        name: result,
    }

    done = subprocess.run(
        ["bash", "-e", "-c", script], env=env, capture_output=True, check=False
    )

    assert (done.returncode == 0) is (result == "success")


@pytest.mark.parametrize(
    "workflow,job_id",
    [
        ("lint_test_on_pull.yml", "ci_tests_gate"),
        ("trivy.yml", "security-scan"),
        ("dependency_review.yml", "review"),
    ],
)
def test_a_failed_scan_cannot_be_ignored(workflow: str, job_id: str) -> None:
    """continue-on-error or warn-only would turn a failure into a pass."""
    job = _load(workflow)["jobs"][job_id]

    assert "continue-on-error" not in job
    for step in job["steps"]:
        assert "continue-on-error" not in step, step.get("name")
        assert "warn-only" not in step.get("with", {}), step.get("name")


def test_sarif_upload_skipped_on_forks() -> None:
    """A fork's read-only token cannot upload, and the secret gate still runs."""
    steps = _load("trivy.yml")["jobs"]["security-scan"]["steps"]
    try:
        upload = next(s for s in steps if "upload-sarif@" in s.get("uses", ""))
    except StopIteration:
        pytest.fail("Trivy SARIF upload step is missing")
    try:
        gate = next(s for s in steps if s.get("name") == "Run Trivy Secret Gate")
    except StopIteration:
        pytest.fail("Run Trivy Secret Gate step is missing")

    assert upload["if"] == f"always() && ({NOT_FORK})"
    # The exact condition: any extra clause could skip the scan on a fork.
    assert gate["if"] == "!cancelled() && steps.checkout.outcome == 'success'"


def test_dependency_review_blocks_high_severity_in_every_scope() -> None:
    """High and critical block, including development tooling."""
    workflow = _load("dependency_review.yml")
    # YAML 1.1 reads the key `on` as the boolean True.
    assert list(workflow[True]) == ["workflow_call"]
    assert workflow["permissions"] == {"contents": "read"}
    steps = workflow["jobs"]["review"]["steps"]
    try:
        review = next(
            s for s in steps if "dependency-review-action@" in s.get("uses", "")
        )
    except StopIteration:
        pytest.fail("Dependency review action step not found")

    assert review["uses"].split("@")[1] == "bbc44d14a204704ccc493733616cd1e93a0321ec"
    assert review["with"]["fail-on-severity"] == "high"
    scopes = {s.strip() for s in review["with"]["fail-on-scopes"].split(",")}
    assert scopes == {"runtime", "development", "unknown"}
