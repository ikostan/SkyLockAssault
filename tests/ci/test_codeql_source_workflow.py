# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_codeql_source_workflow.py
"""Regression tests for the Python source CodeQL workflow."""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github/workflows/codeql_source.yml"
CONFIG = ROOT / ".github/codeql-source-config.yml"


def load(path):
    """Parse a workflow or CodeQL configuration file."""
    return yaml.safe_load(path.read_text(encoding="utf-8"))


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
    assert job["strategy"]["matrix"] == {
        "language": ["python"],
        "build-mode": ["none"],
    }
    steps = job["steps"]
    try:
        init = next(
            step
            for step in steps
            if step.get("uses", "").startswith("github/codeql-action/init@")
        )
    except StopIteration as exc:
        raise AssertionError("CodeQL initialization step is missing") from exc
    try:
        analyze = next(
            step
            for step in steps
            if step.get("uses", "").startswith("github/codeql-action/analyze@")
        )
    except StopIteration as exc:
        raise AssertionError("CodeQL analyze step is missing") from exc
    assert steps.index(init) < steps.index(analyze)
    assert init["with"] == {
        "languages": "${{ matrix.language }}",
        "build-mode": "${{ matrix.build-mode }}",
        "queries": "security-extended",
        "config-file": ".github/codeql-source-config.yml",
    }
    assert analyze["with"]["category"] == "/language:${{ matrix.language }}"


def test_codeql_source_config_paths():
    """Verify the configured CodeQL scan paths and exclusion."""
    config = load(CONFIG)
    assert set(config["paths"]) == {
        ".github/scripts",
        "tests",
        "test/benchmark",
        "workspace",
    }
    assert "obsolete" in config["paths-ignore"]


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
    try:
        checkout = next(
            step
            for step in steps
            if step.get("uses", "").startswith("actions/checkout@")
        )
    except StopIteration as exc:
        raise AssertionError("Missing checkout step") from exc
    assert checkout["with"] == {"persist-credentials": False}
