# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
# tests/ci/test_action_pinning.py
"""Every action in every workflow runs an exact, labelled commit (#1241)."""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_DIR = ROOT / ".github/workflows"
WORKFLOWS = sorted(
    path for path in WORKFLOW_DIR.iterdir() if path.suffix in (".yml", ".yaml")
)
SHA_PIN = re.compile(r"[\w.-]+(?:/[\w.-]+)+@[0-9a-f]{40}")
VERSION_REF = re.compile(r"v?\d[\w.]*|[0-9a-f]{40}")
VERSION_COMMENT = re.compile(r"#.*\bv\d+(?:\.\d+)*\b")


def _uses(workflow: dict[str, Any]) -> list[str]:
    """Return every external action or workflow a workflow calls."""
    found = []
    for job in workflow["jobs"].values():
        found += [job.get("uses")]
        found += [step.get("uses") for step in job.get("steps", [])]
    return [ref for ref in found if ref and not ref.startswith(("./", "$/"))]


def _unpinned(refs: list[str]) -> list[str]:
    """Return the references that aren't pinned to a full commit SHA."""
    return [ref for ref in refs if not SHA_PIN.fullmatch(ref)]


def _branch_refs(refs: list[str]) -> list[str]:
    """Return the references that name a branch instead of a version or SHA."""
    return [ref for ref in refs if not VERSION_REF.fullmatch(ref.rpartition("@")[2])]


def _unlabelled_pins(text: str) -> list[str]:
    """Return SHA pins without a version comment on the line or the line above."""
    lines = text.splitlines()
    missing = []
    for number, line in enumerate(lines):
        pin = SHA_PIN.search(line)
        if not pin or line.lstrip().startswith("#"):
            continue
        above = lines[number - 1].strip() if number else ""
        labelled = VERSION_COMMENT.search(line[pin.end() :]) or (
            above.startswith("#") and VERSION_COMMENT.search(above)
        )
        if not labelled:
            missing.append(pin.group())
    return missing


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.name)
def test_every_action_is_sha_pinned(path: Path) -> None:
    """A tag can be moved to other code; a full commit SHA can't."""
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert not _unpinned(_uses(workflow))


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.name)
def test_every_pin_has_a_version_comment(path: Path) -> None:
    """The comment says which release it is, and Dependabot keeps it current."""
    assert not _unlabelled_pins(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.name)
def test_no_branch_refs(path: Path) -> None:
    """No action follows a branch such as main or master."""
    workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert not _branch_refs(_uses(workflow))


def test_checks_catch_bad_references() -> None:
    """The three checks above report what they are meant to report."""
    good = f"actions/checkout@{'a' * 40}"
    tag, branch = "actions/checkout@v7", "owner/action@master"

    assert _unpinned([good, tag, branch]) == [tag, branch]
    assert _branch_refs([good, tag, branch]) == [branch]
    assert not _unlabelled_pins(f'uses: "{good}"  # v7.0.1')
    assert not _unlabelled_pins(f'# v7.0.1\nuses: "{good}"')
    assert _unlabelled_pins(f'uses: "{good}"  # pinned') == [good]
    assert _unlabelled_pins(f'# pinned\nuses: "{good}"') == [good]


@pytest.mark.parametrize(
    ("name", "job"),
    (("yamllint.yml", "build"), ("lint_test_on_pull.yml", "detect-changes")),
)
def test_checkout_does_not_keep_the_token(name: str, job: str) -> None:
    """These jobs never push, so the checkout must not store the token."""
    workflow = yaml.safe_load((WORKFLOW_DIR / name).read_text(encoding="utf-8"))
    (checkout,) = (
        step
        for step in workflow["jobs"][job]["steps"]
        if step.get("uses", "").startswith("actions/checkout@")
    )
    assert checkout["with"]["persist-credentials"] is False
