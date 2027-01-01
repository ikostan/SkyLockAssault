# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_trivy_workflow.py

"""Structural regression tests for the Trivy security scan workflow."""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_PATH = PROJECT_ROOT / ".github" / "workflows" / "trivy.yml"
TRIVY_ACTION = "aquasecurity/trivy-action"
SHA_PINNED = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")
FIXED_VERSION = re.compile(r"^v\d+\.\d+\.\d+$")


@pytest.fixture(scope="module")
def workflow() -> dict[str, Any]:
    """Parse trivy.yml once for all tests in this module."""
    return yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def trivy_steps(workflow: dict[str, Any]) -> list[dict[str, Any]]:
    """Return all Trivy action steps in the security-scan job."""
    steps = workflow["jobs"]["security-scan"]["steps"]
    return [step for step in steps if step.get("uses", "").startswith(TRIVY_ACTION)]


def _find_step(steps: list[dict[str, Any]], name: str) -> dict[str, Any]:
    """Find a workflow step by its name."""
    for step in steps:
        if step.get("name") == name:
            return step
    raise AssertionError(f"Step '{name}' not found in workflow steps")


def _find_sarif_report(trivy_steps: list[dict[str, Any]]) -> dict[str, Any]:
    """Find the Trivy SARIF report step."""
    for step in trivy_steps:
        if step["with"].get("format") == "sarif":
            return step
    raise AssertionError("SARIF report step not found")


def test_trivy_checks_out_the_triggering_commit(workflow: dict[str, Any]) -> None:
    """Checkout's default ref is the commit that triggered this workflow."""
    checkout = _find_step(
        workflow["jobs"]["security-scan"]["steps"], "Checkout repository"
    )

    assert "ref" not in checkout.get("with", {})
    assert checkout.get("with", {}).get("fetch-depth") != 0


def test_secret_gate_runs_after_checkout_despite_prior_failures(
    workflow: dict[str, Any],
) -> None:
    """The secret gate runs after a successful checkout unless cancelled."""
    steps = workflow["jobs"]["security-scan"]["steps"]
    checkout = _find_step(steps, "Checkout repository")
    gate = _find_step(steps, "Run Trivy Secret Gate")

    assert checkout["id"] == "checkout"
    assert gate["if"] == "!cancelled() && steps.checkout.outcome == 'success'"


def test_sarif_upload_has_timeout(workflow: dict[str, Any]) -> None:
    """The SARIF upload cannot consume the whole job timeout."""
    upload = _find_step(
        workflow["jobs"]["security-scan"]["steps"],
        "Upload Trivy scan results to GitHub Security tab",
    )

    assert upload["timeout-minutes"] == 3


def test_trivy_is_pinned(trivy_steps: list[dict[str, Any]]) -> None:
    """Both Trivy steps use a SHA-pinned action and fixed semantic version."""
    assert len(trivy_steps) == 2
    for step in trivy_steps:
        assert SHA_PINNED.match(step["uses"])
        assert FIXED_VERSION.match(step["with"]["version"])


def test_only_the_secret_scan_fails_the_job(
    trivy_steps: list[dict[str, Any]],
) -> None:
    """Only the all-severity secret scan is allowed to fail the workflow."""
    failing_steps = [
        step for step in trivy_steps if step.get("with", {}).get("exit-code") == "1"
    ]

    assert len(failing_steps) == 1
    gate = failing_steps[0]["with"]
    assert gate["scanners"] == "secret"
    assert "severity" not in gate


def test_trivy_covers_requirements_docs(trivy_steps: list[dict[str, Any]]) -> None:
    """The SARIF report includes the docs tooling requirements file."""
    report = _find_sarif_report(trivy_steps)

    assert report["env"]["TRIVY_FILE_PATTERNS"] == r"pip:requirements-(docs|lint)\.txt"


def test_trivy_report_skips_obsolete_but_secret_gate_does_not(
    trivy_steps: list[dict[str, Any]],
) -> None:
    """SARIF skips obsolete without gating, while the secret gate scans it."""
    report = _find_sarif_report(trivy_steps)
    assert report["with"]["exit-code"] == "0"
    assert "severity" not in report["with"]
    assert "limit-severities-for-sarif" not in report["with"]
    assert report["with"]["skip-dirs"] == "obsolete"
    assert "skip-dirs" not in _find_step(trivy_steps, "Run Trivy Secret Gate")["with"]


def test_trivy_report_skips_only_the_listed_permissive_licenses(
    trivy_steps: list[dict[str, Any]],
) -> None:
    """License scanning stays on; only four permissive licenses are silenced."""
    report = _find_sarif_report(trivy_steps)

    assert "license" in report["with"]["scanners"].split(",")
    assert report["env"]["TRIVY_IGNORED_LICENSES"].split(",") == [
        "MIT",
        "ISC",
        "BSD-2-Clause",
        "Python-2.0",
    ]
