# Copyright (C) 2026 Egor Kostan
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0

"""Regression tests for the repository's Dependabot configuration."""

import pathlib
import re
from typing import Any

import yaml

CONFIG = pathlib.Path(".github/dependabot.yml")
DOCKERFILE = pathlib.Path("Dockerfile")
WORKFLOW_DIR = pathlib.Path(".github/workflows")
REQUIREMENTS_FILES = (
    pathlib.Path("requirements.txt"),
    pathlib.Path(".github/scripts/requirements-docs.txt"),
)


def _config() -> dict[str, Any]:
    """Load the repository's Dependabot configuration."""
    return yaml.safe_load(CONFIG.read_text(encoding="utf-8"))


def _dependency_is_used(ecosystem: str, dependency_name: str) -> bool:
    """Check whether a dependency is directly used in its ecosystem."""
    if ecosystem == "github-actions":
        pattern = re.compile(rf"\buses:\s*{re.escape(dependency_name)}@")
        return any(
            pattern.search(path.read_text(encoding="utf-8"))
            for path in WORKFLOW_DIR.glob("*.yml")
        )

    if ecosystem == "pip":
        normalized_name = re.sub(r"[-_.]+", "-", dependency_name).lower()
        for path in REQUIREMENTS_FILES:
            for line in path.read_text(encoding="utf-8").splitlines():
                match = re.match(r"\s*([A-Za-z0-9_.-]+)", line)
                if (
                    match
                    and re.sub(r"[-_.]+", "-", match.group(1)).lower()
                    == normalized_name
                ):
                    return True
        return False

    if ecosystem == "docker":
        image_name = dependency_name.removeprefix("library/")
        pattern = re.compile(
            rf"^\s*FROM\s+(?:--platform=\S+\s+)?"
            rf"(?:docker\.io/)?(?:library/)?{re.escape(image_name)}(?=[:@\s])",
            re.IGNORECASE,
        )
        return any(
            pattern.search(line)
            for line in DOCKERFILE.read_text(encoding="utf-8").splitlines()
        )

    return False


def test_dependabot_covers_all_ecosystems() -> None:
    """Cover Actions, both pip requirement directories, and the root Dockerfile."""
    entries = _config()["updates"]
    directories = {
        ecosystem: {
            entry["directory"]
            for entry in entries
            if entry["package-ecosystem"] == ecosystem
        }
        for ecosystem in ("github-actions", "pip", "docker")
    }

    assert directories == {
        "github-actions": {"/"},
        "pip": {"/", "/.github/scripts"},
        "docker": {"/"},
    }
    for path in REQUIREMENTS_FILES:
        assert path.is_file()
        path.read_text(encoding="utf-8")

    for entry in entries:
        if entry["package-ecosystem"] in ("pip", "docker"):
            assert entry["schedule"]["interval"] == "weekly"
        if entry["package-ecosystem"] == "pip":
            assert entry["groups"]["pip-minor-patch"]["update-types"] == [
                "minor",
                "patch",
            ]


def test_every_ecosystem_has_a_cooldown() -> None:
    """Require at least seven cooldown days for every configured ecosystem."""
    for entry in _config()["updates"]:
        assert entry["cooldown"]["default-days"] >= 7


def test_ubuntu_stays_on_24_04() -> None:
    """Ignore Ubuntu major/minor updates and pin the current image by digest."""
    try:
        docker = next(
            entry
            for entry in _config()["updates"]
            if entry["package-ecosystem"] == "docker"
        )
    except StopIteration as exc:
        raise AssertionError(
            "Docker ecosystem is missing from Dependabot configuration"
        ) from exc
    try:
        ubuntu_ignore = next(
            item
            for item in docker.get("ignore", [])
            if item["dependency-name"] == "ubuntu"
        )
    except StopIteration as exc:
        raise AssertionError("Ubuntu ignore rule is missing") from exc
    assert set(ubuntu_ignore["update-types"]) == {
        "version-update:semver-major",
        "version-update:semver-minor",
    }

    base_images = re.findall(
        r"^\s*FROM\s+(?:--platform=\S+\s+)?(\S+)",
        DOCKERFILE.read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    assert any(
        re.fullmatch(r"ubuntu:24\.04@sha256:[0-9a-f]{64}", image)
        for image in base_images
    )


def test_no_stale_ignores() -> None:
    """Every ignored dependency must still be directly used in its ecosystem."""
    for entry in _config()["updates"]:
        ecosystem = entry["package-ecosystem"]
        for ignored in entry.get("ignore", []):
            name = ignored["dependency-name"]
            assert _dependency_is_used(
                ecosystem, name
            ), f"Ignore rule for unused {ecosystem} dependency {name!r}"
