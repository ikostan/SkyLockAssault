# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_zizmor_workflow.py
"""Regression tests for the zizmor workflow scan."""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/zizmor.yml"
# zizmor reads these files on its own, without being asked to.
CONFIG_PATHS = (
    "zizmor.yml",
    "zizmor.yaml",
    ".github/zizmor.yml",
    ".github/zizmor.yaml",
)


FORK = (
    "github.event_name == 'pull_request' && "
    "github.event.pull_request.head.repo.full_name != github.repository"
)
NOT_A_FORK = (
    "github.event_name != 'pull_request' || "
    "github.event.pull_request.head.repo.full_name == github.repository"
)


def load():
    """Parse the zizmor workflow."""
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def scan_step():
    """Return the only step that runs zizmor-action."""
    matches = [
        step
        for step in load()["jobs"]["zizmor"]["steps"]
        if step.get("uses", "").startswith("zizmorcore/zizmor-action@")
    ]
    assert len(matches) == 1, "expected exactly one zizmor step"
    return matches[0]


def test_zizmor_triggers():
    """Scan pushes and pull requests to main, and on a schedule."""
    workflow = load()
    triggers = workflow.get("on", workflow.get(True))
    assert set(triggers) == {"push", "pull_request", "schedule"}
    assert triggers["push"] == {"branches": ["main"]}
    assert triggers["pull_request"] == {"branches": ["main"]}
    assert all(schedule.get("cron") for schedule in triggers["schedule"])
    assert triggers["schedule"]


def test_zizmor_is_pinned():
    """Actions are pinned to a SHA and zizmor to a fixed release."""
    steps = load()["jobs"]["zizmor"]["steps"]
    for step in steps:
        assert re.fullmatch(r"[^@\s]+@[0-9a-f]{40}", step["uses"]), step["uses"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", scan_step()["with"]["version"])


def test_zizmor_runs_online_audits():
    """Online audits stay on, results are uploaded, and no token is inlined."""
    inputs = scan_step()["with"]
    assert inputs.get("online-audits", True) is True
    assert inputs["advanced-security"] == f"${{{{ {NOT_A_FORK} }}}}"
    assert "token" not in inputs
    assert all("run" not in step for step in load()["jobs"]["zizmor"]["steps"])


def test_zizmor_permissions():
    """No default scope; the job gets only what the SARIF upload needs."""
    workflow = load()
    assert workflow["permissions"] == {}
    assert set(workflow["jobs"]) == {"zizmor"}
    job = workflow["jobs"]["zizmor"]
    assert job["permissions"] == {
        "actions": "read",
        "contents": "read",
        "security-events": "write",
    }
    assert job["steps"][0]["with"] == {"persist-credentials": False}


def test_zizmor_ignores_nothing():
    """No config file or inline comment hides a finding.

    Add an ignore only with a reason, and narrow this test to match it.
    """
    assert [name for name in CONFIG_PATHS if (ROOT / name).exists()] == []
    assert "config" not in scan_step()["with"]
    for path in sorted((ROOT / ".github").rglob("*.y*ml")):
        assert "zizmor: ignore" not in path.read_text(encoding="utf-8"), path.name


def test_zizmor_stays_report_only_on_fork_pull_requests():
    """A fork cannot upload, so its findings must not turn the run red."""
    assert scan_step()["continue-on-error"] == f"${{{{ {FORK} }}}}"
