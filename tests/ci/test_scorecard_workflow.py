# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_scorecard_workflow.py
"""Regression tests for the OpenSSF Scorecard workflow."""

import re
from pathlib import Path

import yaml

WORKFLOW = Path(__file__).resolve().parents[2] / ".github/workflows/scorecard.yml"
APPROVED_ACTIONS = [
    "actions/checkout",
    "ossf/scorecard-action",
    "actions/upload-artifact",
    "github/codeql-action/upload-sarif",
]


def load_workflow():
    """Parse the Scorecard workflow."""
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def test_scorecard_triggers():
    """Run only on pushes to main and a weekly schedule."""
    workflow = load_workflow()
    triggers = workflow.get("on", workflow.get(True))
    assert set(triggers) == {"push", "schedule"}
    assert triggers["push"] == {"branches": ["main"]}
    assert len(triggers["schedule"]) == 1
    assert re.fullmatch(r"\d+ \d+ \* \* [0-6]", triggers["schedule"][0]["cron"])


def test_scorecard_uses_only_approved_actions():
    """Only the approved, SHA-pinned actions run in the Scorecard job."""
    steps = load_workflow()["jobs"]["scorecard"]["steps"]
    actions = []
    for step in steps:
        assert "run" not in step
        action, pin = step["uses"].split("@")
        assert re.fullmatch(r"[0-9a-f]{40}", pin)
        actions.append(action)
    assert actions == APPROVED_ACTIONS
    assert steps[0]["with"]["persist-credentials"] is False
    assert steps[1]["with"] == {
        "results_file": "results.sarif",
        "results_format": "sarif",
        "publish_results": True,
    }
    assert steps[2]["with"]["path"] == steps[1]["with"]["results_file"]
    assert steps[3]["with"]["sarif_file"] == steps[1]["with"]["results_file"]


def test_scorecard_permissions():
    """Only the Scorecard job receives its explicitly scoped permissions."""
    workflow = load_workflow()
    assert workflow["permissions"] == {"contents": "read"}
    jobs = workflow["jobs"]
    assert jobs["scorecard"]["permissions"] == {
        "contents": "read",
        "issues": "read",
        "pull-requests": "read",
        "checks": "read",
        "security-events": "write",
        "id-token": "write",
    }
    assert all(
        job.get("permissions", {}).get("id-token") != "write"
        for name, job in jobs.items()
        if name != "scorecard"
    )


def test_scorecard_job_restrictions():
    """The workflow and job satisfy Scorecard publication restrictions."""
    workflow = load_workflow()
    assert not {"env", "defaults"} & workflow.keys()
    job = workflow["jobs"]["scorecard"]
    assert not {"env", "defaults", "container", "services"} & job.keys()
    assert job["runs-on"] == "ubuntu-24.04"
    assert job["timeout-minutes"] > 0
