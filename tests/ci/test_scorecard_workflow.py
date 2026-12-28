# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_scorecard_workflow.py
"""Regression tests for the OpenSSF Scorecard workflow."""

import re
from pathlib import Path

import pytest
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
    cron = triggers["schedule"][0]["cron"]
    match = re.fullmatch(r"([0-9]{1,2}) ([0-9]{1,2}) \* \* [0-6]", cron)
    assert match is not None, f"Expected a weekly cron schedule, got {cron!r}"
    minute, hour = map(int, match.groups())
    assert 0 <= minute <= 59, f"Invalid minute in {cron!r}"
    assert 0 <= hour <= 23, f"Invalid hour in {cron!r}"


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


def test_scorecard_checks_out_the_triggering_commit():
    """Checkout must use the event's repository and ref."""
    checkout = load_workflow()["jobs"]["scorecard"]["steps"][0]
    assert {"repository", "ref"}.isdisjoint(checkout["with"])


@pytest.mark.parametrize(
    "action",
    [
        pytest.param("actions/upload-artifact", id="artifact"),
        pytest.param("github/codeql-action/upload-sarif", id="code-scanning"),
    ],
)
def test_sarif_upload_requires_a_report_and_no_cancellation(action):
    """Allow uploads after scan failures if a report exists, unless cancelled."""
    steps = load_workflow()["jobs"]["scorecard"]["steps"]
    try:
        upload = next(step for step in steps if step["uses"].startswith(f"{action}@"))
    except StopIteration:
        pytest.fail(f"Missing upload action: {action}", pytrace=False)
    report = steps[1]["with"]["results_file"]
    assert upload["if"] == "${{ !cancelled() && hashFiles('" + report + "') != '' }}"


def test_sarif_artifact_is_short_lived():
    """Keep the downloadable report under its expected name for five days."""
    artifact = load_workflow()["jobs"]["scorecard"]["steps"][2]
    assert artifact["with"]["name"] == "scorecard-results"
    assert artifact["with"]["retention-days"] == 5


def test_scorecard_runs_one_at_a_time():
    """Queue scans so an older run cannot replace newer findings."""
    assert load_workflow()["concurrency"] == {
        "group": "scorecard",
        "cancel-in-progress": False,
    }


def test_sarif_artifact_upload_cannot_use_up_the_job_timeout():
    """A stalled artifact upload must leave time for the code-scanning upload."""
    job = load_workflow()["jobs"]["scorecard"]
    artifact = job["steps"][2]
    assert 0 < artifact["timeout-minutes"] < job["timeout-minutes"]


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
