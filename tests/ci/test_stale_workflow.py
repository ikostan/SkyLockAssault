# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# \tests\ci\test_stale_workflow.py

"""Regression checks for the workflow that marks and closes stale items (#1477)."""

import pathlib
import re

import yaml

WORKFLOW = (
    pathlib.Path(__file__).resolve().parents[2] / ".github" / "workflows" / "stale.yml"
)


def _job():
    """Return the parsed `stale` job."""
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["stale"]


def _step():
    """Return the only step of the `stale` job."""
    (step,) = _job()["steps"]
    return step


def test_job_has_exactly_the_permissions_it_needs():
    """Deleting the saved list needs `actions: write`; nothing else is added."""
    assert _job()["permissions"] == {
        "actions": "write",
        "issues": "write",
        "pull-requests": "write",
    }


def test_issues_with_a_milestone_are_exempt():
    """A planned issue is never marked stale or closed."""
    assert _step()["with"]["exempt-all-issue-milestones"] is True


def test_stale_action_is_pinned_to_a_commit():
    """A moved tag cannot change what runs with write access."""
    assert re.fullmatch(r"actions/stale@[0-9a-f]{40}", _step()["uses"])
