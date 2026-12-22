# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

"""Regression coverage for the events and configuration used by release drafts."""

from pathlib import Path
from string import Template

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
GITHUB_DIR = PROJECT_ROOT / ".github"
WORKFLOW_PATH = GITHUB_DIR / "workflows" / "release_drafter_pr.yml"
CONFIG_PATH = GITHUB_DIR / "release-drafter.yml"


def test_release_drafter_refreshes_for_open_reopen_and_new_commits_only():
    """Editing pull request metadata alone must not trigger a draft update."""
    # BaseLoader preserves GitHub Actions' unquoted "on" as a string.
    workflow = yaml.load(
        WORKFLOW_PATH.read_text(encoding="utf-8"), Loader=yaml.BaseLoader
    )
    assert set(workflow["on"]["pull_request"]["types"]) == {
        "opened",
        "reopened",
        "synchronize",
    }


def test_release_note_has_title_reference_and_author():
    """Use the namespaced variables and keep the PR reference intact."""
    config = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    line = Template(config["change-template"]).substitute(
        CHANGE_TITLE="Animate the loading screen",
        CHANGE_REFERENCE="#1467",
        CHANGE_AUTHOR="contributor",
    )

    assert line == "* Animate the loading screen (#1467) @contributor"


def test_both_draft_workflows_use_the_same_action_revision_and_config():
    """Both entry points must render drafts with the same template support."""
    revisions = []
    for path in (WORKFLOW_PATH, WORKFLOW_PATH.with_name("release_drafter.yml")):
        workflow = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
        steps = [
            step
            for job in workflow["jobs"].values()
            for step in job["steps"]
            if step.get("uses", "").startswith("release-drafter/release-drafter@")
        ]

        assert len(steps) == 1, path.name
        (drafter,) = steps
        assert drafter["with"]["config-name"] == CONFIG_PATH.name, path.name
        revisions.append(drafter["uses"])

    assert revisions[0] == revisions[1]
