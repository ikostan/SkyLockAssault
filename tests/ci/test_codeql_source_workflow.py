# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_codeql_source_workflow.py
"""Regression tests for the source CodeQL workflow (Python and Actions)."""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/codeql_source.yml"
CONFIG = ROOT / ".github/codeql-source-config.yml"


def load(path):
    """Parse a workflow or CodeQL configuration file."""
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def find_step(steps, action):
    """Return the first step that uses the given action, or fail the test."""
    try:
        return next(
            step for step in steps if step.get("uses", "").startswith(f"{action}@")
        )
    except StopIteration as exc:
        raise AssertionError(f"Missing {action} step") from exc


def matrix_entry(language):
    """Return the analyze job's matrix entry for one language."""
    entries = load(WORKFLOW)["jobs"]["analyze"]["strategy"]["matrix"]["include"]
    matches = [entry for entry in entries if entry["language"] == language]
    assert len(matches) == 1, f"expected one matrix entry for {language}"
    return matches[0]


def test_codeql_source_triggers():
    """Verify the CodeQL workflow triggers on main branches and a schedule."""
    workflow = load(WORKFLOW)
    triggers = workflow.get("on", workflow.get(True))
    assert set(triggers) == {"push", "pull_request", "schedule"}
    assert triggers["push"] == {"branches": ["main"]}
    assert triggers["pull_request"] == {"branches": ["main"]}
    assert triggers["schedule"]
    assert all(schedule.get("cron") for schedule in triggers["schedule"])


def test_codeql_source_scans_python():
    """Verify CodeQL scans Python with the configured analysis settings."""
    job = load(WORKFLOW)["jobs"]["analyze"]
    assert matrix_entry("python") == {
        "language": "python",
        "build-mode": "none",
        "config-file": ".github/codeql-source-config.yml",
    }
    steps = job["steps"]
    init = find_step(steps, "github/codeql-action/init")
    analyze = find_step(steps, "github/codeql-action/analyze")
    assert steps.index(init) < steps.index(analyze)
    assert init["with"] == {
        "languages": "${{ matrix.language }}",
        "build-mode": "${{ matrix.build-mode }}",
        "queries": "security-extended",
        "config-file": "${{ matrix.config-file }}",
    }
    assert analyze["with"]["category"] == "/language:${{ matrix.language }}"


def test_codeql_source_scans_actions():
    """Verify CodeQL also scans the workflows, without the Python paths filter."""
    strategy = load(WORKFLOW)["jobs"]["analyze"]["strategy"]
    entries = strategy["matrix"]["include"]
    assert [entry["language"] for entry in entries] == ["python", "actions"]
    assert strategy["fail-fast"] is False
    assert matrix_entry("actions") == {
        "language": "actions",
        "build-mode": "none",
        "config-file": "",
    }


def test_codeql_source_config_paths():
    """Verify the configured CodeQL scan paths and exclusion."""
    config = load(CONFIG)
    assert set(config["paths"]) == {
        ".github/scripts",
        "tests",
        "test/benchmark",
        "workspace",
    }
    assert config["paths-ignore"] == ["obsolete"]


def test_codeql_source_is_pinned_and_least_privilege():
    """Verify pinned actions and least-privilege workflow permissions."""
    workflow = load(WORKFLOW)
    assert workflow["permissions"] == {"contents": "read"}
    assert set(workflow["jobs"]) == {"analyze"}
    job = workflow["jobs"]["analyze"]
    assert job["permissions"] == {
        "actions": "read",
        "contents": "read",
        "security-events": "write",
    }
    steps = job["steps"]
    assert all(
        re.fullmatch(r"[^@\s]+@[0-9a-f]{40}", step["uses"])
        for step in steps
        if "uses" in step
    )
    checkout = find_step(steps, "actions/checkout")
    assert checkout["with"] == {"persist-credentials": False}
